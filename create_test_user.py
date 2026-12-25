#!/usr/bin/env python
"""Create a test user for member portal access."""
import sys
sys.path.insert(0, 'packages/database')

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from packages.database.rg_db.models import Base, User, MemberProfile

# Create engine (pointing to test database)
engine = create_engine("postgresql+psycopg://royal:royal@localhost:5433/royal_gym_test")
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

session = SessionLocal()

# Check if user already exists
existing = session.execute(select(User).where(User.email == "test@royal.gym")).scalar_one_or_none()
if existing:
    print(f"User already exists: {existing.email}")
    print(f"ID: {existing.id}, Role: {existing.role}, Status: {existing.status}")
else:
    # Create a new test user
    user = User(
        full_name="Test Member",
        email="test@royal.gym",
        phone="+919876543210",
        role="MEMBER",
        status="ACTIVE",
        username="testmember",
    )
    # Set password - use hash_password
    from security import hash_password
    user.password_hash = hash_password("TestPass!2025")
    
    session.add(user)
    session.commit()
    print(f"Created test user: {user.email}")
    print(f"ID: {user.id}, Role: {user.role}, Status: {user.status}")
    print(f"Password: TestPass!2025 (you can use this to login)")

# Also create member profile
profile = session.execute(
    select(MemberProfile).where(MemberProfile.user_id == user.id)
).scalar_one_or_none()
if not profile:
    profile = MemberProfile(user_id=user.id, membership_status="ACTIVE")
    session.add(profile)
    session.commit()
    print(f"Created member profile for user {user.id}")

session.close()
print("\nTest user created successfully!")
print("Login at: http://localhost:3000")
print("Use email: test@royal.gym")
print("Use password: TestPass!2025")