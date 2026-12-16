import enum

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class TaskStatus(str, enum.Enum):
    complete = "complete"
    not_complete = "not complete"
    in_progress = "in progress"
    blocked = "blocked"


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(String)
    non_priority_flag = Column(Boolean, default=False, nullable=False)
    status = Column(String, default=TaskStatus.not_complete.value)
    estimated_days = Column(Integer, default=0)
    estimated_hours = Column(Integer, default=0)
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    blocked_at = Column(DateTime, nullable=True)
    blocked_reason = Column(String, nullable=True)
    blocked_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    previous_status = Column(String, nullable=True)
    total_blocked_seconds = Column(Integer, default=0, nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True)

    version_major = Column(Integer, default=1, nullable=False)
    version_minor = Column(Integer, default=0, nullable=False)
    version_patch = Column(Integer, default=0, nullable=False)
    parent_task_id = Column(Integer, ForeignKey("tasks.id"), nullable=True)

    created_by = Column(Integer, ForeignKey("users.id"))

    creator = relationship("User", foreign_keys=[created_by])
    blocker = relationship("User", foreign_keys=[blocked_by])
    department = relationship("Department")
    category = relationship("Category", back_populates="tasks")
    parent_task = relationship("Task", foreign_keys=[parent_task_id], remote_side="Task.id")

    @property
    def version(self) -> str:
        return f"{self.version_major}.{self.version_minor}.{self.version_patch}"
