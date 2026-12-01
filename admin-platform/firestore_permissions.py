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
