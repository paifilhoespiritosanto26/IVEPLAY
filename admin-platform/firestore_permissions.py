"""Central role policy for the founder hierarchy, staged before integration."""
FOUNDER="super_admin"
CHEF="chef_master"
ULTRA="ultra_master"
MASTER="master_revenda"
ROLES=frozenset({FOUNDER,CHEF,ULTRA,MASTER})
CHILD_ROLES={
    FOUNDER:frozenset({CHEF,ULTRA,MASTER}),
    CHEF:frozenset({ULTRA,MASTER}),
    ULTRA:frozenset({MASTER}),
    MASTER:frozenset(),
}

def can_create_panel(actor_role,target_role):
    return target_role in CHILD_ROLES.get(actor_role,())

def is_founder(role):
    return role==FOUNDER

def can_manage_panel(actor_id,actor_role,target_id,target_role,target_ancestors):
    if actor_id==target_id or target_role==FOUNDER or actor_role not in ROLES or target_role not in ROLES:
        return False
    return actor_role==FOUNDER or (actor_role in (CHEF,ULTRA) and actor_id in target_ancestors and can_create_panel(actor_role,target_role))

def valid_parent(parent_role,child_role):
    return can_create_panel(parent_role,child_role)

# Platform-wide capabilities are denied by default to every commercial role.
FOUNDER_ONLY=frozenset({
    "chef.create","chef.manage","networks.read_all","accounts.read_all",
    "catalog.create","catalog.delete","catalog.publish",
    "catalog.edit_download","catalog.edit_gallery","portal.configure",
    "platform.configure","audit.read_all","permissions.configure",
    "payment_platform.configure","app_access.configure"
})

def has_founder_capability(role,capability):
    return role==FOUNDER and capability in FOUNDER_ONLY

def require_founder_capability(role,capability):
    if not has_founder_capability(role,capability):
        raise PermissionError("Founder-only operation")

# Commercial CHEF has unlimited credit issuance, restricted to its own network.
def has_intrinsic_unlimited_credits(role, account=None):
    # Only new metered sales override the legacy Chef entitlement.
    if role==CHEF and account and account.get("metered_panel") is True:
        return False
    return role in (FOUNDER,CHEF)

def can_view_network(actor_id,actor_role,owner_id,owner_ancestors):
    if actor_role not in ROLES:
        return False
    return actor_role==FOUNDER or actor_id==owner_id or (
        actor_role in (CHEF,ULTRA) and actor_id in owner_ancestors
    )

def can_issue_unlimited_to(actor_id,actor_role,target_id,target_role,target_ancestors):
    return has_intrinsic_unlimited_credits(actor_role) and can_manage_panel(
        actor_id,actor_role,target_id,target_role,target_ancestors)
