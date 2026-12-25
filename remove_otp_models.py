with open('packages/database/rg_db/models.py', 'r') as f:
    content = f.read()

# Remove OtpChallenge class
content = content.replace('''class OtpChallenge(Base):
    __tablename__ = 'otp_challenges'

    id = Column(Integer, primary_key=True)
    phone = Column(String(20), nullable=False)
    code_hash = Column(String(64), nullable=False)
    ip = Column(String(45), nullable=False)
    attempts = Column(Integer, default=0)
    max_attempts = Column(Integer, default=5)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=func.now())

    def __repr__(self) -> str:
        return f'<OtpChallenge phone={self.phone!r}>')''', '')

# Remove OwnerLoginChallenge class
content = content.replace('''class OwnerLoginChallenge(Base):
    __tablename__ = 'owner_login_challenges'

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False)
    token_hash = Column(String(64), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)
    last_totp_step = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=func.now())

    def __repr__(self) -> str:
        return f'<OwnerLoginChallenge user_id={self.user_id!r}>')''', '')

with open('packages/database/rg_db/models.py', 'w') as f:
    f.write(content)
print('Removed OtpChallenge and OwnerLoginChallenge from models')