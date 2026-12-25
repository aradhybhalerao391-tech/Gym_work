with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Add sha256_hex function
if 'def sha256_hex' not in content:
    new_func = '''\ndef sha256_hex(raw: str) -> str:
    \"\"\"Generate a SHA256 hex hash.\"\"\"
    import hashlib
    return hashlib.sha256(raw.encode()).hexdigest()'''

    if 'def sha256_hex' not in content:
        content = content.rstrip() + new_func
        with open('backend/api/app/security.py', 'w') as f:
            f.write(content)
        print('Added sha256_hex to security.py')
    else:
        print('sha256_hex already exists')
else:
    print('sha256_hex already exists')