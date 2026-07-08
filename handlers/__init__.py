from handlers.common import router as common_router
from handlers.admin import router as admin_router
from handlers.booking import router as booking_router
from handlers.my_bookings import router as my_bookings_router
from handlers.info import router as info_router
from handlers.fallback import router as fallback_router

# Order matters: specific handlers first, fallback (no-filter) last
all_routers = [
    common_router,
    admin_router,
    booking_router,
    my_bookings_router,
    info_router,
    fallback_router,   # must be last — catches all unhandled updates
]
