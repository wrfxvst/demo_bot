from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, ForeignKey, Text, BigInteger, Index,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salon_name = Column(String, nullable=False, default="Пример Studio")
    address = Column(String, nullable=False, default="")
    phone = Column(String, nullable=False, default="")
    maps_url = Column(String, nullable=False, default="")
    work_start = Column(String, nullable=False, default="10:00")   # "HH:MM"
    work_end = Column(String, nullable=False, default="20:00")     # "HH:MM"
    slot_step_minutes = Column(Integer, nullable=False, default=30)
    booking_horizon_days = Column(Integer, nullable=False, default=14)
    min_lead_minutes = Column(Integer, nullable=False, default=60)
    about_text = Column(Text, nullable=True)
    faq_text = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class Service(Base):
    __tablename__ = "services"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    master_links = relationship("MasterService", back_populates="service", lazy="selectin")
    bookings = relationship("Booking", back_populates="service")


class Master(Base):
    __tablename__ = "masters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    service_links = relationship("MasterService", back_populates="master", lazy="selectin")
    schedules = relationship("MasterSchedule", back_populates="master", lazy="selectin")
    bookings = relationship("Booking", back_populates="master")


class MasterService(Base):
    __tablename__ = "master_services"

    id = Column(Integer, primary_key=True, autoincrement=True)
    master_id = Column(Integer, ForeignKey("masters.id", ondelete="CASCADE"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id", ondelete="CASCADE"), nullable=False)

    master = relationship("Master", back_populates="service_links")
    service = relationship("Service", back_populates="master_links")


class MasterSchedule(Base):
    __tablename__ = "master_schedule"

    id = Column(Integer, primary_key=True, autoincrement=True)
    master_id = Column(Integer, ForeignKey("masters.id", ondelete="CASCADE"), nullable=False)
    weekday = Column(Integer, nullable=False)   # 0=Mon … 6=Sun
    start = Column(String, nullable=True)       # "HH:MM"
    end = Column(String, nullable=True)         # "HH:MM"
    is_day_off = Column(Boolean, nullable=False, default=False)

    master = relationship("Master", back_populates="schedules")


class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tg_id = Column(BigInteger, unique=True, nullable=False, index=True)
    tg_username = Column(String, nullable=True)
    name = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    is_seed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    bookings = relationship("Booking", back_populates="client")


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    short_code = Column(String, nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id", ondelete="CASCADE"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False)
    master_id = Column(Integer, ForeignKey("masters.id"), nullable=False)
    starts_at = Column(DateTime, nullable=False)   # UTC, naive
    ends_at = Column(DateTime, nullable=False)     # UTC, naive
    status = Column(String, nullable=False, default="pending")
    comment = Column(Text, nullable=True)
    rescheduled_from = Column(Integer, ForeignKey("bookings.id"), nullable=True)
    reminded_24h = Column(Boolean, nullable=False, default=False)
    reminded_2h = Column(Boolean, nullable=False, default=False)
    is_seed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    client = relationship("Client", back_populates="bookings")
    service = relationship("Service", back_populates="bookings", lazy="selectin")
    master = relationship("Master", back_populates="bookings", lazy="selectin")

    __table_args__ = (
        Index("ix_bookings_starts_at", "starts_at"),
        Index("ix_bookings_master_starts", "master_id", "starts_at"),
    )


class Admin(Base):
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tg_id = Column(BigInteger, unique=True, nullable=False)
    name = Column(String, nullable=False, default="Admin")
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
