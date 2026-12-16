from datetime import datetime
import enum

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class TaskBlockRequestType(str, enum.Enum):
    block = "block"
    unblock = "unblock"


class TaskBlockRequestStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class TaskBlockRequest(Base):
    __tablename__ = "task_block_requests"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False, index=True)
    requested_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    request_type = Column(String, default=TaskBlockRequestType.block.value, nullable=False, index=True)
    status = Column(String, default=TaskBlockRequestStatus.pending.value, nullable=False, index=True)
    reason = Column(String, nullable=False)
    review_comment = Column(String, nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    reviewed_at = Column(DateTime, nullable=True)

    task = relationship("Task")
    requester = relationship("User", foreign_keys=[requested_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])
