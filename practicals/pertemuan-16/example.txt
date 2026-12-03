import json
def handle(raw):
    try:
        req = json.loads(raw)
        if not isinstance(req, dict) or req.get('action') != 'ping':
            return {'ok':False,'error':'unknown action'}
        return {'ok':True,'response':'pong'}
    except (ValueError, TypeError):
        return {'ok':False,'error':'invalid JSON'}
for raw in ['{"action":"ping"}', '{}', 'not json']:
    print(handle(raw))
