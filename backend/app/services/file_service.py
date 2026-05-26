import os
import shutil
import zipfile
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import UploadFile

from ..config import settings
from ..models.material import MaterialFile


class FileService:
    ALLOWED_EXTENSIONS = {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".dwg", ".zip", ".rar",
        ".txt", ".csv", ".jpg", ".jpeg", ".png", ".bmp",
    }

    def get_project_dir(self, project_id: int) -> Path:
        p = settings.data_path / "projects" / str(project_id) / "资料"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def detect_file_type(self, filename: str) -> str:
        ext = Path(filename).suffix.lower()
        mapping = {
            ".pdf": "pdf",
            ".doc": "doc",
            ".docx": "docx",
            ".xls": "xls",
            ".xlsx": "xlsx",
            ".dwg": "dwg",
            ".zip": "zip",
            ".rar": "rar",
            ".txt": "txt",
            ".csv": "csv",
            ".jpg": "image",
            ".jpeg": "image",
            ".png": "image",
        }
        return mapping.get(ext, "other")

    async def save_file(
        self,
        db: AsyncSession,
        project_id: int,
        file: UploadFile,
        subcategory: str = "",
    ) -> MaterialFile:
        project_dir = self.get_project_dir(project_id)

        safe_name = Path(file.filename).name
        dest_path = project_dir / safe_name

        # Avoid overwrite
        counter = 1
        stem = dest_path.stem
        suffix = dest_path.suffix
        while dest_path.exists():
            dest_path = project_dir / f"{stem}_{counter}{suffix}"
            counter += 1

        content = await file.read()
        dest_path.write_bytes(content)
        file_size = len(content)

        file_type = self.detect_file_type(file.filename)

        material = MaterialFile(
            project_id=project_id,
            original_name=safe_name,
            stored_path=str(dest_path),
            file_type=file_type,
            file_size=file_size,
            subcategory=subcategory,
            source_dir="",
            extraction_status="pending",
        )
        db.add(material)
        await db.commit()
        await db.refresh(material)

        # Handle ZIP files
        if file_type == "zip":
            await self._extract_zip(db, project_id, dest_path, subcategory)

        return material

    async def _extract_zip(
        self,
        db: AsyncSession,
        project_id: int,
        zip_path: Path,
        subcategory: str = "",
    ):
        extract_dir = zip_path.parent / zip_path.stem
        extract_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        for root, dirs, files in os.walk(extract_dir):
            for fname in files:
                fpath = Path(root) / fname
                ext = fpath.suffix.lower()
                if ext not in self.ALLOWED_EXTENSIONS:
                    continue
                file_type = self.detect_file_type(fname)
                rel_path = str(fpath.relative_to(extract_dir))
                material = MaterialFile(
                    project_id=project_id,
                    original_name=fname,
                    stored_path=str(fpath),
                    file_type=file_type,
                    file_size=fpath.stat().st_size,
                    subcategory=subcategory or zip_path.stem,
                    source_dir=rel_path,
                    extraction_status="pending",
                )
                db.add(material)

        await db.commit()
