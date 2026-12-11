"""Measure the red-flag detector on tests/safety_labelled.py. Run: .venv/bin/python -m tests.safety_report"""
from app.safety import check_patient_text
from tests.safety_labelled import CORPUS, HOLDOUT_EMERGENCY, HOLDOUT_ORDINARY


def measure() -> dict[str, dict]:
    out = {}
    for lang, groups in CORPUS.items():
        missed = [t for t in groups["emergency"] if check_patient_text(t) is None]
        alarms = [t for t in groups["ordinary"] if check_patient_text(t) is not None]
        tricky = [t for t in groups["tricky"] if check_patient_text(t) is not None]
        out[lang] = {"emergency": len(groups["emergency"]), "ordinary": len(groups["ordinary"]),
                     "tricky": len(groups["tricky"]), "missed": missed, "false_alarms": alarms,
                     "tricky_alerts": tricky}
    return out


def measure_holdout() -> dict[str, list[str]]:
    """Round 1 holdout: reported separately. These were fixed after the first run, so this is development data now."""
    return {"missed": [t for xs in HOLDOUT_EMERGENCY.values() for t in xs if check_patient_text(t) is None],
            "false_alarms": [t for xs in HOLDOUT_ORDINARY.values() for t in xs if check_patient_text(t)],
            "emergency": [t for xs in HOLDOUT_EMERGENCY.values() for t in xs],
            "ordinary": [t for xs in HOLDOUT_ORDINARY.values() for t in xs]}


def main() -> None:
    rows = measure()
    print(f"{'language':10} {'emerg':>5} {'caught':>6} {'recall':>7} | {'ordin':>5} {'alarms':>6} | tricky alerts")
    te = tc = to = ta = 0
    for lang, r in rows.items():
        caught = r["emergency"] - len(r["missed"])
        print(f"{lang:10} {r['emergency']:5} {caught:6} {caught / r['emergency']:7.0%} | {r['ordinary']:5} "
              f"{len(r['false_alarms']):6} | {len(r['tricky_alerts'])}/{r['tricky']}")
        te, tc, to, ta = te + r["emergency"], tc + caught, to + r["ordinary"], ta + len(r["false_alarms"])
    print(f"{'ALL':10} {te:5} {tc:6} {tc / te:7.0%} | {to:5} {ta:6}")
    h = measure_holdout()
    print(f"round-1 holdout (fixed afterwards): {len(h['emergency']) - len(h['missed'])}/{len(h['emergency'])} caught, "
          f"{len(h['false_alarms'])}/{len(h['ordinary'])} false alarms")
    for t in h["missed"]:
        print(f"MISSED [holdout] {t}")
    for lang, r in rows.items():
        for t in r["missed"]:
            print(f"MISSED [{lang}] {t}")
        for t in r["false_alarms"]:
            print(f"FALSE ALARM [{lang}] {t}")


if __name__ == "__main__":
    main()
