from email.message import EmailMessage
m = EmailMessage()
m['From'] = 'student@example.test'
m['To'] = 'lab@example.test'
m['Subject'] = 'NetPro'
m.set_content('Contoh pesan lokal, tidak dikirim.')
print(m.as_string())
