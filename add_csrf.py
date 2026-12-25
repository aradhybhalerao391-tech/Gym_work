with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Add new_csrf_token function at the end
new_func = '''

def new_csrf_token() -> str:
    \"\"\"Generate a new CSRF token.\"\"\"
    import hashlib
    import secrets
    return hashlib.sha256(secrets.token_bytes(32).hex().encode()).hexdigest()'''

if 'def new_csrf_token' not in content:
    content = content.rstrip() + new_func
    with open('backend/api/app/security.py', 'w') as f:
        f.write(content)
    print('Added new_csrf_token to security.py')
else:
    print('new_csrf_token already exists')