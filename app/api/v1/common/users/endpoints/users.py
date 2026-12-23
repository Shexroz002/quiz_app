from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi_pagination import Page

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.models.account.user import User
from app.schemas.account.users import UserListSchema, UserContactListSchema, UserDetailPatchSchema
from app.services.account.users import UserService, get_user_service

users_router = APIRouter(prefix="",)


@users_router.get("/{user_id}/", response_model=UserListSchema)
async def get_user(user_id: int, user_service: UserService = Depends(get_user_service)):
    user = await user_service.get(user_id)
    # Bellashuv bots have no profile to show.
    if getattr(user, "is_bot", False):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@users_router.put("/{user_id}/avatar/")
async def upload_avatar(
        user_id: int,
        avatar: UploadFile = File(...),
        user_service: UserService = Depends(get_user_service)
):
    return await user_service.upload_avatar(user_id, avatar)


@users_router.put("/{user_id}/", response_model=UserDetailPatchSchema)
async def update_user(
        user_id: int,
        user_update: UserDetailPatchSchema,
        user_service: UserService = Depends(get_user_service),
        current_user: User = Depends(get_current_user),
):
    return await user_service.update_user(user_id, current_user, user_update)


@users_router.get("/search", response_model=Page[UserContactListSchema])
async def search_users(
        search: str = None,
        user_service: UserService = Depends(get_user_service),
        current_user: User = Depends(get_current_user),
):
    return await user_service.search_users_for_contact(current_user_id=current_user.id, search=search)
