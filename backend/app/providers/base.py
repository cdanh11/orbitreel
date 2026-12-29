"""Giao diện chung cho provider nguồn clip."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ClipCandidate:
    source_id: str
    page_url: str
    file_url: str
    duration_s: float
    width: int
    height: int


class ProviderBase(ABC):
    name: str

    @abstractmethod
    def search(
        self, query: str, orientation: str = "vertical", per_page: int = 10, page: int = 1
    ) -> list[ClipCandidate]:
        """Tìm clip theo từ khoá, trả về danh sách ứng viên."""
        pass

    @abstractmethod
    def download(self, candidate: ClipCandidate, dest_dir: Path) -> Path:
        """Tải clip về thư mục đích, trả về đường dẫn file local."""
        pass


class ProviderError(Exception):
    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
