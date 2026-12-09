"""Values every template can use, without each view having to pass them."""
from .views import in_group


def roles(request):
    """Tell the templates which staff role the current user has (for the nav bar links)."""
    user = request.user
    if not user.is_authenticated:
        return {'is_control_room': False, 'is_responder': False}
    return {'is_control_room': in_group(user, 'control_room'), 'is_responder': in_group(user, 'responder')}
