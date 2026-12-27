import json, sys
sys.path.insert(0, 'C:\\Users\\Jeremy\\Project\\CogniFinance_working\\test')
import fake_model_runtime as fake
_original = fake.build_reply
def build_reply(user_text, mode='normal'):
    payload = json.loads(_original(user_text, 'normal'))
    for entry in payload.get('rows', []):
        if entry.get('kind') == 'row':
            entry['roles'] = entry['roles'].replace('S', 'I')
    return json.dumps(payload, separators=(',', ':'))
fake.build_reply = build_reply
raise SystemExit(fake.main(sys.argv[1:]))
