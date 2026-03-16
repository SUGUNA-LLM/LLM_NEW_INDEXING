from fastapi import APIRouter

from app.api.routes import main, upload, admin, books, documents

api_router = APIRouter()
api_router.include_router(main.router)
api_router.include_router(upload.router)
api_router.include_router(admin.router)
api_router.include_router(books.router)
api_router.include_router(documents.router)
