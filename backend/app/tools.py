from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from .db import Session, Order

INLINE_TOOLS = frozenset({'get_order_status', 'get_current_time'})


class OrderInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    order_id: str = Field(pattern=r'^TS-[0-9]{4}$')


class TimeInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    timezone: str = Field(default='Asia/Tokyo', min_length=1, max_length=100)


def execute_tool(name: str, arguments: dict, user_id: str) -> dict:
    """Authorization comes from the authenticated run owner, never model arguments."""
    if name == 'get_current_time':
        try:
            params = TimeInput.model_validate(arguments)
            now = datetime.now(ZoneInfo(params.timezone))
        except (ValidationError, ZoneInfoNotFoundError, ValueError):
            return {'error': 'Supply a valid IANA timezone such as Asia/Tokyo, Europe/London or UTC.'}
        return {'timezone': params.timezone, 'datetime': now.isoformat(), 'date': now.date().isoformat(), 'weekday': now.strftime('%A')}
    if name != 'get_order_status':
        return {'error': 'This function is not permitted.'}
    try:
        params = OrderInput.model_validate(arguments)
    except ValidationError:
        return {'error': 'Supply an order_id such as TS-1001; no other fields are accepted.'}
    with Session() as db:
        order = db.get(Order, params.order_id)
        if order is None or order.user_id != user_id:
            return {'error': 'Order not found for this account.'}
        return {'order_id': order.id, 'item': order.item,
                'status': order.status, 'estimated_delivery': order.delivery}
