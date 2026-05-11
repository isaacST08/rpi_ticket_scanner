from tickets_lib import *


@service
def complete_todo(uid: str, undo: bool = False):
    """
    Complete a to-do item by its UID. Assumes that UIDs are unique between
    different to-do lists.

    Parameters
    ----------
    uid : str
        The UID of the to-do item to complete.
    undo : bool
        Whether to undo the completion action. i.e. when set to `True`, moves
        the ticket with `uid` from `COMPLETED` to `NEEDS_ACTION`.
    """
    # Get a list of to-do lists, excluding the shopping list.
    todo_lists = [
        name
        for name in state.names()
        if name.startswith("todo.") and name != "todo.shopping_list"
    ]

    # Determine the new item status.
    new_status = ItemStatus.NEEDS_ACTION if undo else ItemStatus.COMPLETED

    # Search for a to-do item with the requested UID.
    # Breaks after the first match.
    item_completed = False
    for todo_list in todo_lists:
        items = TodoList(todo_list)

        for item in items.items:
            if item.uid == uid:
                if new_status != item.status:
                    todo.update_item(
                        entity_id=todo_list,
                        item=uid,
                        status=new_status,
                        blocking=True,
                    )

                item_completed = True
                break

        if item_completed:
            break
