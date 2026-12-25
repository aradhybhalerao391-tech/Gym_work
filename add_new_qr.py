with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Add new_qr_token function
if 'def new_qr_token' not in content:
    new_func = '''\ndef new_qr_token() -> tuple[str, str]:
    \"\"\"Generate QR token and short code.\"\"\"
    import secrets
    import hashlib
    raw = secrets.token_hex(32)
    short = secrets.token_hex(4).upper()
    return raw, short'''

    if 'def new_qr_token' not in content:
        content = content.rstrip() + new_func
        with open('backend/api/app/security.py', 'w') as f:
            f.write(content)
        print('Added new_qr_token to security.py')
    else:
        print('new_qr_token already exists')
else:
    print('new_qr_token already exists')