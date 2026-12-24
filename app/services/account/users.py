import os
import uuid
from secrets import token_hex, token_urlsafe

from fastapi import HTTPException, UploadFile, Depends
from sqlalchemy import delete, or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database.base import get_db
from app.core.security.password_hash import hash_password
from app.models import Contact, SessionParticipant
from app.models.account.user_subject import UserSubject
from app.models.notification.device_token import DeviceToken
from app.models.quiz.mistake_review import MistakeReview
from app.models.account.user import User
from app.utils.datetime import utc_now
from app.repositories.account import UserRepository, UserSubjectRepository
from app.services.base import BaseService
from app.services.pdf.storage_service import StorageService


class UserService(BaseService):

    def __init__(self, db: AsyncSession, file_storage: StorageService):
        super().__init__(UserRepository(db))
        self.user_subject_repo = UserSubjectRepository(db)
        self.db = db
        self.storage = file_storage

    async def update_user(
            self,
            user_id: int,
            current_user,
            update_schema,
    ):
        if current_user.id != user_id:
            raise HTTPException(403, "Permission denied")

        user = await self.get(user_id)
        subject_ids = update_schema.subject_ids
        if subject_ids:
            await self.user_subject_repo.create_or_update_subject(user.id, subject_ids)

        update_data = update_schema.model_dump(exclude_unset=True)
        user_update_data = await self.repo.update(user, update_data)
        await self.db.commit()
        return user_update_data

    async def delete_account(self, user: User) -> None:
        """Delete the person, keep the row.

        The row stays because everything the person did points at it:
        attempts, quizzes, group results, chat messages. Dropping it would
        either cascade those away or break the foreign keys -- and a group's
        past leaderboard would lose a column it needs to add up.

        So the person is erased instead of the row:

        * Identifiers are cleared. This is not only about hiding them -- the
          columns are UNIQUE, so leaving a value behind would stop that same
          phone number or Telegram account from ever registering again.
        * The password becomes one nobody holds, so a stolen hash is worth
          nothing.
        * Copies made elsewhere are cleared too. The username was copied into
          `session_participants.nickname` when they joined a quiz, and their
          name into `contacts.name` when someone added them -- neither would
          be touched by writing to `users` alone.
        * `deleted_at` hides the row from every query that shows people
          (`User.visible`).

        Idempotent: deleting an already deleted account does nothing, so a
        retried request cannot scramble the username twice.
        """
        if user.deleted_at is not None:
            return

        # Friendship is not history: it is a live link, and it carries a copy
        # of the name. Both directions go.
        await self.db.execute(
            delete(Contact).where(
                or_(Contact.user_id == user.id, Contact.friend_id == user.id)
            )
        )
        # Things that would keep reaching the person: their phones' push
        # tokens, and the mistake bank, whose daily reminder goes out by push.
        # The subjects they picked only shape their own catalogue.
        for model in (DeviceToken, MistakeReview, UserSubject):
            await self.db.execute(delete(model).where(model.user_id == user.id))
        # Past leaderboards read this, not `users`.
        await self.db.execute(
            update(SessionParticipant)
            .where(SessionParticipant.user_id == user.id)
            .values(nickname="O'chirilgan foydalanuvchi")
        )

        user.deleted_at = utc_now()
        user.is_active = False

        # UNIQUE columns. The random suffix is only so this cannot collide
        # with a live account that happens to be called "deleted_12".
        user.username = f"deleted_{user.id}_{token_hex(3)}"
        user.phone_number = None
        user.email = None
        user.telegram_id = None

        user.password_hash = hash_password(token_urlsafe(32))

        user.first_name = None
        user.last_name = None
        user.profile_image = None
        user.bio = None
        user.school_name = None
        user.date_of_birth = None
        user.gender = None

        await self.db.commit()

    async def upload_avatar(self, user_id: int, avatar: UploadFile):
        user = await self.repo.get(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        allowed_types = {
            "image/jpeg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
        }

        if avatar.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="Only jpg, png, webp allowed")

        ext = allowed_types[avatar.content_type]
        job_id = uuid.uuid4()
        file_name = f"{job_id}{ext}"
        file_path = os.path.join(self.storage.upload_dir, file_name)

        await self.storage.save_pdf(avatar, file_path)

        db_path = f"{settings.AVATAR_DIR}/{file_name}"
        await self.repo.update(user, {"profile_image": db_path})

        return {
            "msg": "Avatar uploaded",
            "profile_image": db_path,
        }

    async def get_by_username(self, username: str):
        return await self.repo.get_by_username(username)

    async def search_users_for_contact(self, current_user_id: int, search: str = None):
        return await self.repo.users_with_contact_status(current_user_id=current_user_id, search=search)


def get_user_service(db: AsyncSession = Depends(get_db)) -> UserService:
    storage = StorageService(
        upload_dir=settings.AVATAR_DIR,
        max_size_bytes=settings.MAX_PDF_SIZE,
    )
    return UserService(db, storage)
