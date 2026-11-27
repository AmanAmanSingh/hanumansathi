"""Lazy service container wiring repositories to services, following IntelliCare."""
from functools import lru_cache
from app.shared.db_connection import DBConnection
from app.repository.user_repository import UserRepository
from app.repository.home_repository import HomeRepository
from app.repository.chat_repository import ChatRepository
from app.services.auth_service import AuthService
from app.services.user_service import UserService
from app.services.home_service import HomeService
from app.services.chat_service import ChatService
from app.services.ai_service import AIService


class ServiceContainer:
    def __init__(self):
        self.db_connection = DBConnection()
        self._user_repo = None
        self._home_repo = None
        self._chat_repo = None
        self._ai_service = None
        self._auth_service = None
        self._user_service = None
        self._home_service = None
        self._chat_service = None

    @property
    def user_repo(self):
        if self._user_repo is None:
            self._user_repo = UserRepository(self.db_connection)
        return self._user_repo

    @property
    def home_repo(self):
        if self._home_repo is None:
            self._home_repo = HomeRepository()
        return self._home_repo

    @property
    def chat_repo(self):
        if self._chat_repo is None:
            self._chat_repo = ChatRepository(self.db_connection)
        return self._chat_repo

    @property
    def ai_service(self):
        if self._ai_service is None:
            self._ai_service = AIService()
        return self._ai_service

    @property
    def auth_service(self):
        if self._auth_service is None:
            self._auth_service = AuthService(self.user_repo)
        return self._auth_service

    @property
    def user_service(self):
        if self._user_service is None:
            self._user_service = UserService(self.user_repo)
        return self._user_service

    @property
    def home_service(self):
        if self._home_service is None:
            self._home_service = HomeService(self.home_repo)
        return self._home_service

    @property
    def chat_service(self):
        if self._chat_service is None:
            self._chat_service = ChatService(self.chat_repo, self.ai_service)
        return self._chat_service


@lru_cache
def get_container() -> ServiceContainer:
    return ServiceContainer()


def get_auth_service(): return get_container().auth_service
def get_user_service(): return get_container().user_service
def get_home_service(): return get_container().home_service
def get_chat_service(): return get_container().chat_service
