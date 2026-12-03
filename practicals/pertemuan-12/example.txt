import json
import xml.etree.ElementTree as ET
s = json.dumps({'host':'lab','rtt':24})
print(json.loads(s))
print(ET.fromstring('<host>lab</host>').text)
def dispatch(req):
    if req['method'] == 'add': return sum(req['params'])
    raise ValueError('Unknown method')
print(dispatch({'method':'add','params':[2,3]}))
