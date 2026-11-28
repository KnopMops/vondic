from app.core.extensions import db
from app.models.group import Group
from app.models.user import User


class GroupService:
    @staticmethod
    def create_group(data, user_id):
        name = data.get("name")
        description = data.get("description")

        if not name:
            return None, "Group name is required"

        new_group = Group(name=name, description=description, owner_id=user_id)
        owner = User.query.get(user_id)
        if owner:
            new_group.participants.append(owner)

        try:
            db.session.add(new_group)
            db.session.commit()
            return new_group, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def join_group(invite_code, user_id):
        group = Group.query.filter_by(invite_code=invite_code).first()
        if not group:
            group = Group.query.get(invite_code)
        if not group:
            return None, "Invalid invite code"

        user = User.query.get(user_id)
        if not user:
            return None, "User not found"

        if bool(getattr(group, "require_approval", False)) and str(group.owner_id) != str(user_id):
            from app.models.join_request import JoinRequest
            existing = JoinRequest.query.filter_by(
                target_type="group", target_id=group.id, user_id=user_id, status="pending"
            ).first()
            if not existing:
                req = JoinRequest(
                    target_type="group", target_id=group.id, user_id=user_id, status="pending"
                )
                db.session.add(req)
                db.session.commit()
                try:
                    from app.api.v1.community.join_requests import push_join_request_bot_message
                    push_join_request_bot_message(req.id, group.owner_id, group.name, "group", user)
                except Exception:
                    pass
            return group, "pending_approval"

        if user in group.participants:
            return group, None

        try:
            group.participants.append(user)
            db.session.commit()
            return group, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def get_group_by_id(group_id):
        return Group.query.get(group_id)

    @staticmethod
    def get_user_groups(user_id):
        user = User.query.get(user_id)
        if not user:
            return []

        try:
            from app.services.messaging.ollama_service import OllamaService

            OllamaService.ensure_chat_with_ai(user_id)
        except Exception as e:
            print(f"Error ensuring AI chat: {e}")

        groups_list = []
        joined_ids = set()
        for g in user.groups:
            d = g.to_dict() if hasattr(g, "to_dict") else g
            d["is_pending_approval"] = False
            groups_list.append(d)
            joined_ids.add(str(g.id))

        try:
            from app.models.join_request import JoinRequest
            pending_reqs = JoinRequest.query.filter_by(user_id=user_id, target_type="group", status="pending").all()
            for req in pending_reqs:
                if str(req.target_id) not in joined_ids:
                    g = Group.query.get(req.target_id)
                    if g:
                        d = g.to_dict() if hasattr(g, "to_dict") else g
                        d["is_pending_approval"] = True
                        d["join_request_id"] = req.id
                        groups_list.append(d)
                        joined_ids.add(str(g.id))
        except Exception:
            pass

        return groups_list

    @staticmethod
    def add_participant(
        group_id, target_user_id=None, requester_id=None, target_username=None
    ):
        group = Group.query.get(group_id)
        if not group:
            return None, "Group not found"

        requester = User.query.get(requester_id)
        if not requester or requester not in group.participants:
            return None, "Only participants can add participants"

        user_to_add = None
        if target_user_id:
            user_to_add = User.query.get(target_user_id)
        if not user_to_add and target_username:
            user_to_add = User.query.filter_by(
                username=target_username).first()

        if not user_to_add:
            return None, "User not found"

        if user_to_add in group.participants:
            return None, "User is already a participant"

        try:
            group.participants.append(user_to_add)
            db.session.commit()
            return group, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def is_owner(group_id, user_id):
        group = Group.query.get(group_id)
        if not group:
            return False
        return str(group.owner_id) == str(user_id)

    @staticmethod
    def update_group(group_id, data):
        group = Group.query.get(group_id)
        if not group:
            return None, "Group not found"
        if data.get("name") is not None:
            group.name = data["name"]
        if data.get("description") is not None:
            group.description = data["description"]
        if data.get("avatar_url") is not None:
            group.avatar_url = data["avatar_url"]
        try:
            db.session.commit()
            return group, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def leave_group(group_id, user_id):
        group = Group.query.get(group_id)
        if not group:
            return None, "Group not found"
        user = User.query.get(user_id)
        if not user:
            return None, "User not found"
        if user not in group.participants:
            return None, "Not a participant"
        try:
            group.participants.remove(user)
            db.session.commit()
            return group, None
        except Exception as e:
            db.session.rollback()
            return None, str(e)

    @staticmethod
    def search_groups(query, user_id):
        user = User.query.get(user_id)
        if not user:
            return []
        # Поиск только по ID (в соответствии с шифрованием названий)
        results = Group.query.filter(
            (Group.id == query) | (Group.invite_code == query)
        ).all()
        return [g for g in results if user not in g.participants]
