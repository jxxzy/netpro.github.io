import json
def encode_message(user, text):
    if not user.strip() or not text.strip() or len(text)>180:
        raise ValueError('Pesan tidak valid')
    return (json.dumps({'user':user,'text':text})+'\n').encode()
print(encode_message('A','Halo').decode(), end='')
