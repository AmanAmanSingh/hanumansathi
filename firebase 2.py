import firebase_admin
from firebase_admin import credentials, auth

cred = credentials.Certificate("firebasekey.json")
firebase_admin.initialize_app(cred)

custom_token = auth.create_custom_token("test-uid")
print(custom_token.decode())
