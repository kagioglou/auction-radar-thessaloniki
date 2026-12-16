removed += 1
    return removed


def merge(history: dict, source_results: dict[str, list[dict]], source_ok: dict[str, bool], now: str, week: str) -> list[dict]:
    records = history.setdefault("records", {})
    current_keys_by_source: dict[str, set[str]] = {s:set() for s in source_results}
    out = []
    tracked = ["title", "address", "sqm", "price", "auction_date", "transaction", "url", "floor", "bedrooms", "parking", "category", "description", "documents"]

    for source, items in source_results.items():
        for item in items:
            key = item["key"]
            current_keys_by_source[source].add(key)
            old = records.get(key)
            if not old:
                rec = {**item, "first_seen": now, "first_seen_week": week, "last_seen": now, "active": True, "status": "NEW", "changes": []}
            else:
                changes = []
                for field in tracked:
                    if old.get(field) != item.get(field):
                        changes.append({"field":field,"from":old.get(field),"to":item.get(field)})
                rec = {**old, **item, "last_seen": now, "active": True, "status": "CHANGE" if changes else "ACTIVE", "changes": changes}
                rec.setdefault("first_seen", old.get("first_seen", now))
                rec.setdefault("first_seen_week", old.get("first_seen_week", week))
            rec["score_auto"] = auto_score(rec)
            records[key] = rec
            out.append(rec)

    # Mark missing records inactive only when that particular source scrape succeeded.
    for key, rec in list(records.items()):
        source = rec.get("source")
        if source_ok.get(source) and key not in current_keys_by_source.get(source, set()):
            if rec.get("active"):
                rec["active"] = False
                rec["status"] = "REMOVED"
                rec["removed_at"] = now

    # Preserve the last known AADE notices during a temporary outage; retain
    # removed notices for the dedicated archive view. Other sources unchanged.
    for key, rec in records.items():
        if rec.get("source") == "AADE" and key not in current_keys_by_source.get("AADE", set()):
            out.append(rec)

    out.sort(key=lambda x: (x.get("status") == "NEW", x.get("status") == "CHANGE", x.get("score_auto") or 0), reverse=True)
    return out


def main() -> int:
    DATA.mkdir(exist_ok=True)
    WEEKLY.mkdir(parents=True, exist_ok=True)
    now = iso_now()
    week = iso_week_key()
    history = load_json(HISTORY_FILE, {"version":1,"last_week_key":None,"records":{}})
    removed_duplicates = cleanup_history_duplicates(history)
    if removed_duplicates:
        print(f"Removed legacy Prosperty duplicates: {removed_duplicates}")

    # Archive prior week BEFORE merging the new week's state.
    weekly_entry = archive_previous_week(history, week, now)
    weekly_index = load_json(WEEKLY_INDEX_FILE, {"snapshots":[]})
    if weekly_entry:
        snapshots = [x for x in weekly_index.get("snapshots", []) if x.get("week") != weekly_entry["week"]]
        snapshots.insert(0, weekly_entry)
        weekly_index["snapshots"] = snapshots[:104]
        dump_json(WEEKLY_INDEX_FILE, weekly_index)

    session = requests.Session()
    session.headers.update(HEADERS)
    jobs = {
        "eAuction24": scrape_eauction24,
        "Prosperty": scrape_prosperty,
        "Delfi": scrape_delfi,
        "AADE": scrape_aade,
    }
    results: dict[str, list[dict]] = {}
    source_meta = {}
    source_ok = {}
    for name, fn in jobs.items():
        try:
            items = fn(session)
            if not items:
                raise RuntimeError("0 listings parsed; source layout may have changed")
            results[name] = items
            source_ok[name] = True
            source_meta[name] = {"ok":True,"count":len(items),"checked_at":now,"error":None}
            print(f"{name}: {len(items)}")
        except Exception as exc:
            results[name] = []
            source_ok[name] = False
            source_meta[name] = {"ok":False,"count":0,"checked_at":now,"error":str(exc)[:300]}
            print(f"{name}: ERROR {exc}", file=sys.stderr)

    current = merge(history, results, source_ok, now, week)
    history["updated_at"] = now
    history["last_week_key"] = week
    dump_json(HISTORY_FILE, history)
    dump_json(CURRENT_FILE, {"updated_at":now,"week":week,"sources":source_meta,"source_links":SOURCE_LINKS,"items":current})
    if not WEEKLY_INDEX_FILE.exists():
        dump_json(WEEKLY_INDEX_FILE, weekly_index)

    # We succeed when at least one source worked, so one temporary source outage does not block the radar.
    return 0 if any(source_ok.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
