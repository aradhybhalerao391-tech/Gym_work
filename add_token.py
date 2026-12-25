with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Check if new_token exists
if 'def new_token' not in content:
    new_func = '''

def new_token(raw: str = None) -> str:
    \"\"\"Generate a new token.\"\"\"
    import hashlib
    import secrets
    if raw:
        return hashlib.sha256((raw + secrets.token_hex(16)).encode()).hexdigest()
    return hashlib.sha256(secrets.token_bytes(32).hex().encode()).hexdigest()'''

    content = content.rstrip() + new_func
    with open('backend/api/app/security.py', 'w') as f:
        f.write(content)
    print('Added new_token to security.py')
else:
    print('new_token already exists')