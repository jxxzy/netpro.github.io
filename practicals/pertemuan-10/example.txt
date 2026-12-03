# pip install flask (virtual environment lokal)
from flask import Flask, jsonify, request
app = Flask(__name__)
devices = []
@app.get('/devices')
def get_devices():
    return jsonify(devices)
@app.post('/devices')
def add_device():
    b = request.get_json(silent=True)
    if not isinstance(b, dict) or not isinstance(b.get('name'), str) or not b['name'].strip():
        return jsonify(error='name wajib'), 400
    d = {'id':len(devices)+1, 'name':b['name'][:80]}
    devices.append(d)
    return jsonify(d), 201
if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8000)
