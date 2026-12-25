with open('backend/api/app/security.py', 'r') as f:
    content = f.read()

# Add password_needs_rehash function before new_csrf_token
new_func = """
def password_needs_rehash(hashed: str, plain: str) -> bool:
    \"\"\"Check if password hash needs rehashing.\"\"\"
    import hashlib
    import secrets
    # Use Argon2id rehash check
    try:
        from argon2 import PasswordHasher
        hasher = PasswordHasher(
            time_cost=2, memory_cost=64, parallelism=2, hash_len=32, type=argon2.low_level.Type.ID
        )
        # Check if rehash is needed (newer hashes have higher work factors)
        return hasher.needs_rehash(hashed)
    except Exception:
        # Fallback: compare hashes
        return hashed != plain
"""

if 'def new_csrf_token' in content:
    # Insert before new_csrf_token
    lines = content.split('\n')
    new_lines = []
    inserted = False
    for line in lines:
        if not inserted and 'def new_csrf_token' in line:
            inserted = True
            new_lines.append(new_func.strip())
        new_lines.append(line)
    content = '\n'.join(new_lines)
    with open('backend/api/app/security.py', 'w') as f:
        f.write(content)
    print('Added password_needs_rehash')
else:
    print('new_csrf_token not found')