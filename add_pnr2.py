with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Add password_needs_rehash function before verify_secret
new_func = "def password_needs_rehash(hashed: str, plain: str) -> bool:\n"
new_func += "    \"\"\"Check if password hash needs rehashing.\"\"\"\n"
new_func += "    from argon2 import PasswordHasher\n"
new_func += "    hasher = PasswordHasher(\n"
new_func += "        time_cost=2, memory_cost=64, parallelism=2, hash_len=32, type=argon2.low_level.Type.ID\n"
new_func += "    )\n"
new_func += "    try:\n"
new_func += "        return hasher.needs_rehash(hashed)\n"
new_func += "    except Exception:\n"
new_func += "        # Fallback comparison\n"
new_func += "        import hashlib\n"
new_func += "        return hashlib.pbkdf2_hmac('sha256', plain.encode(), b'salt', 100000) != hashlib.pbkdf2_hmac('sha256', hashed.encode(), b'salt', 100000)\n"

# Insert before verify_secret
if 'def verify_secret' in content:
    content = content.replace('def verify_secret', new_func + 'def verify_secret')
    with open('backend/api/app/security.py', 'w') as f:
        f.write(content)
    print('Added password_needs_rehash')
else:
    print('verify_secret not found')