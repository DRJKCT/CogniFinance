import json, sys, os
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\Jeremy\Project\CogniFinance_working\_gate_tmp\slice3c"
for name in sys.argv[1:]:
    d = json.load(open(os.path.join(ROOT, name), encoding="utf-8"))
    print("#" * 25, name)
    for pname, p in d["producers"].items():
        s = p["summary"]
        print(f"== producer {pname}: attempted={s.get('attempted_docs')} abstained={s.get('abstained_docs')} labels={s.get('label_rows')} extracted={s.get('extracted_rows')} paired={s.get('paired')} missed={s.get('missed')} correct={s.get('correct_rows')} recall={s.get('recall')} precision={s.get('precision')} row_acc={s.get('row_accuracy')} silent_wrong_rows={s.get('silent_wrong_rows')} silent_wrong_docs={s.get('silent_wrong_docs')} flagged={s.get('flagged_wrong_rows')} states={ {k:v for k,v in s.get('state_counts',{}).items() if v} } failures={s.get('failure_counts')} causes={s.get('cause_counts')}")
        for did, doc in p["documents"].items():
            codes = doc.get("codes") or {}
            causes = doc.get("causes") or {}
            states = {k: v for k, v in (doc.get("state_counts") or {}).items() if v}
            print(f"  - {did}: expected={doc.get('expected_outcome')} outcome={doc.get('outcome')} failure={doc.get('failure_code')} labels={doc.get('label_rows')} extracted={doc.get('extracted_rows')} paired={doc.get('paired')} correct={doc.get('correct_rows')} states={states} codes={codes} causes={causes} lines_skipped={doc.get('lines_skipped')} oracle={doc.get('oracle_expected')}->{doc.get('oracle_reported')} bal_mm={doc.get('balance_mismatches')} silent_wrong={doc.get('silent_wrong_rows')} row_acc={doc.get('row_accuracy')}")
