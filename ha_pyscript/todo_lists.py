from collections.abc import Callable
import asyncio
import random

from tickets_lib import *

# **=======================================**
# ||          <<<<< OPTIONS >>>>>          ||
# **=======================================**

# Ordered map of fallback academic deliverable types.
DELIVERABLE_TYPES_MAP = {
    "Exam": "Exam",
    "Assignment": "Assignment",
    "Thesis": "Thesis",
    "Project": "Project",
    "Presentation": "Presentation",
    "Test": "Exam",
    "Quiz": "Exam",
    "Report": "Assignment",
    "Midterm": "Exam",
    "Final Day to": "Last Day",
    "Final": "Exam",
    "Paper": "Assignment",
    "Reading": "Reading",
    "Book": "Reading",
    "Last Day": "Last Day",
}


# **=============================================**
# ||          <<<<< SHOPPING LIST >>>>>          ||
# **=============================================**


@event_trigger(
    "shopping_list_updated",
    "action == 'add' and item.get('name', '').lower() in ['print', 'print costco', 'print costcos']",
)
def print_shopping_list(**kwargs):
    """
    Prints the shopping list of the system when a item called "print", "print
    costco" or "print costcos" (case insensitive) is added to the shopping list.

    The list is separated into two lists, one for regular shopping and one for
    Costco. When a Costco list is printed, only those items ending with
    "costco(s)" will be printed. Vise versa for regular lists.
    """
    cmd_name = kwargs.get("item", {}).get("name", "print")
    print_costco = "costco" in cmd_name

    # Remove the print command entry from the shopping list.
    shopping_list.remove_item(name=cmd_name)

    shopping_list.sort()

    # Get the items either for Costco or not for Costco.
    items = [
        e
        for e in get_todo_items("todo.shopping_list")
        if "summary" in e
        and (print_costco ^ (not e["summary"].lower().endswith(" - costco")))
        and e.get("status", "") == "needs_action"
    ]

    item_names = [
        remove_suffix(e["summary"], ["costco", "costcos"], case_sensitive=False)
        .strip(" -")
        .capitalize()
        for e in items
    ]

    # Generate the typst for the ticket.
    ec = f"""
        #set text(size: 1.2em)
        #set list(marker: align(horizon, square(size: 6mm, stroke: 0.9mm)))

        #let items = ({" ".join([f'"{e}",' for e in item_names])}).sorted(key: it => lower(it)).map(e => [#e])

        #context [
            #let short_items = (c0: (), c1: ())
            #let long_items = ()
            #let c_index = 0

            #(for item in items {{
                let item_width = measure(list(item)).width
                if item_width > page.width * 0.44 {{
                    long_items.push(item)
                }} else {{
                    if c_index == 0 {{
                        short_items.c0.push(item)
                        c_index = 1
                    }} else {{
                        short_items.c1.push(item)
                        c_index = 0
                    }}
                }}
            }})

            #grid(
                columns: (1fr, 1fr),
                column-gutter: 5pt,
                list(..short_items.c0),
                list(..short_items.c1),
            )
            #list(..long_items)
        ]
        """

    try:
        print_ticket(
            ticket_type=f"{"Costco " if print_costco else ""}Shopping List",
            extra_content=ec,
        )

        # Complete the items we made the list from.
        for item in items:
            # Get the id for the item, fallback to "print" because we know it
            # doesn't exist.
            item_id = item.get("uid", item.get("summary", "print"))

            todo.update_item(
                entity_id="todo.shopping_list",
                item=item_id,
                status=ItemStatus.COMPLETED,
            )

    except Exception as err:
        log.error(f"There was a problem printing the ticket: {err}")


# Clear the completed items from the shopping list every morning at 03:00.
@time_trigger("cron(0 3 * * *)")
def clear_shopping_list_completed_items(**kargs):
    shopping_list.clear_completed_items()


# **============================================**
# ||          <<<<< HASS ACTIONS >>>>>          ||
# **============================================**


@service
def calendar_to_todos(
    todo_list_entity_id: str = "",
    calendar_entity_id: str = "",
    start_date_time: str | None = None,
    end_date_time: str | None = None,
    duration: dict | None = None,
):
    """
    Get items from a calendar and convert them into to-dos.

    Parameters
    ----------
    todo_list_entity_id : str
        The entity id of the to-do list to add the generated to-dos to.
    calendar_entity_id : str
        The entity id of the calendar to get and generate the to-dos from.
    start_date_time : str | None
        The string represented date time for the start cutoff for calendar
        entries. If `None`, then defaults to now.
    end_date_time : str | None
        The string represented date time for the end cutoff for calendar
        entries. Mutually exclusive with `duration`.
    duration : dict | None
        The duration past `start_end_time` to get calendar entries from.
        Mutually exclusive with `end_date_time`.
    """
    # Update the selected calendar.
    homeassistant.update_entity(entity_id=calendar_entity_id)

    # Get the events from the calendar.
    calendar_kargs = {
        "entity_id": calendar_entity_id,
        "start_date_time": start_date_time,
        "end_date_time": end_date_time,
        "duration": duration,
    }
    events = calendar.get_events(
        **{k: v for k, v in calendar_kargs.items() if v is not None}
    )[calendar_entity_id]["events"]

    # Get already existing todos from the selected todo list.
    existing_items = get_todo_items(todo_list_entity_id)

    for event in events:
        # Base data for the todo.
        data = {
            "entity_id": todo_list_entity_id,
            "item": event["summary"],
        }

        # Extra data parsed from the calendar event description.
        (desc, extra_data) = parse_todo_item_description(event.get("description", ""))

        # Get the old item to replace, if one exists.
        old_item = None
        old_extra_data = {}
        old_desc: str | None = None
        for i, item in enumerate(existing_items):
            if "summary" in item and item["summary"] == event["summary"]:
                old_item = existing_items.pop(i)

                (old_desc, old_extra_data) = parse_todo_item_description(old_item)

                # Update the item we will be updating to use explicitly use its uid.
                if "uid" in old_item:
                    data["item"] = old_item["uid"]
                    break

        # Determine the due date and time of the todo.
        if "start" in event:
            if "T" in event["start"]:
                data["due_datetime"] = event["start"].replace("T", " ")
            elif "due_time" in extra_data:
                data["due_datetime"] = f"{event["start"]} {extra_data["due_time"]}"
            else:
                data["due_date"] = event["start"]

        # Merge the old and new extra data.
        item_updated = False
        if old_item is not None:
            item_updated = desc != old_desc

            # Determine if the item's due date was updated.
            if not item_updated:
                new_due = data.get("due_datetime", data.get("due_date", "")).replace(
                    " ", "T"
                )[:16]
                old_due = old_item.get("due", "")[:16]
                item_updated = new_due != old_due

            # Determine if extra_data entries were added.
            if not item_updated:
                for k, v in extra_data.items():
                    if k not in old_extra_data or (old_extra_data[k] != v):
                        item_updated = True
                        break

            # Determine if extra_data entries were removed.
            if not item_updated:
                for k, v in old_extra_data.items():
                    if k not in extra_data and k != "state":
                        item_updated = True
                        break

        # Transfer the state of the old todo to the new todo.
        extra_data["state"] = old_extra_data.get("state", {})

        # Set/increase the revision number.
        extra_data["state"]["revision"] = (
            1
            if old_item is None
            else (
                old_extra_data.get("state", {}).get("revision", 1) + int(item_updated)
            )
        )

        # Merge the now updated
        data["description"] = merge_todo_item_description(desc, extra_data)

        # If a todo with the same name already exists, then update it, otherwise
        # create a new one.
        if old_item is not None:
            todo.update_item(**data)
        else:
            todo.add_item(**data)


@service
def print_university_tickets():
    """Print tickets for university deliverables."""
    items = get_todo_items("todo.university")

    for item in items:
        (
            uid,
            status,
            revision,
            summary,
            due_date,
            due_time,
            description,
            extra_data,
            state,
        ) = unwrap_todo_item(item)

        class_name: str | None = None
        deliverable_name: str | None = None
        deliverable_type: str = "Academic Deliverable"

        # Parse the class name and deliverable name from the item's summary.
        summary_components = summary.split(" - ", 1)
        class_name = summary_components[0]
        if len(summary_components) > 1:
            deliverable_name = summary_components[1]

        # Try to parse a more descriptive deliverable type from the name of the
        # deliverable.
        if "type" in extra_data:
            deliverable_type = str(extra_data["type"])
        elif deliverable_name is not None:
            for key, val in DELIVERABLE_TYPES_MAP.items():
                if key.lower() in deliverable_name.lower():
                    deliverable_type = val
                    break

        # Print the ticket if it is not already printed.
        if (
            state.get("revision_printed", -1) < revision
            and extra_data.get("do_print", True) is True
            and status == "needs_action"
        ):
            print_ticket(
                ticket_type=deliverable_type,
                title=deliverable_name,
                extra_content=description,
                sub_title=class_name,
                due_date=due_date,
                due_time=due_time,
                uid=uid,
                revision=revision,
            )

            state["revision_printed"] = revision

        # Update the item.
        todo.update_item(
            entity_id="todo.university",
            item=uid,
            description=merge_todo_item_description(description, extra_data),
        )


def print_todo_list_tickets(entity_id: str):
    """
    Print tickets for a to-do list.

    Parameters
    ----------
    entity_id : str
        The entity id of the to-do list to print tickets from.
    """
    # Get the items from the to-do list.
    items = get_todo_items(entity_id)

    for item in items:
        (
            uid,
            status,
            revision,
            summary,
            due_date,
            due_time,
            description,
            extra_data,
            state,
        ) = unwrap_todo_item(item)

        if uid == "":
            log.warning(f'Todo item from "{entity_id}" had an empty uid.')
            continue

        # Print the ticket if it is not already printed.
        if (
            state.get("revision_printed", -1) < revision
            and extra_data.get("do_print", True) is True
            and status == "needs_action"
        ):
            print_ticket(
                ticket_type="todo",
                title=summary,
                extra_content=description,
                due_date=due_date,
                due_time=due_time,
                uid=uid,
                revision=revision,
            )

            state["revision_printed"] = revision

        # Update the item.
        todo.update_item(
            entity_id=entity_id,
            item=uid,
            description=merge_todo_item_description(description, extra_data),
        )


@service
def print_todo_list_tickets_service(entity_id: str):
    print_todo_list_tickets(entity_id)


@service
@state_trigger("todo.university")
@time_trigger("cron(* * * * * */15)")
def update_and_print_university_todos():
    pyscript.calendar_to_todos(
        todo_list_entity_id="todo.university",
        calendar_entity_id="calendar.isaac_university_deliverables",
        duration={"hours": 24 * 14},
    )
    task.sleep(1)
    pyscript.print_university_tickets()


def update_print_todo_list_factory(todo_list: str) -> Callable:
    """
    Generates a service function to automatically print to-dos from the
    requested to-do list.

    Parameters
    ----------
    todo_list : str
        The name of the todo list to automatically print tickets from.

    Returns
    -------
    Callable
        The service function for the automatic ticket printing.
    """

    lock = asyncio.Lock()

    @state_trigger(f"todo.{todo_list}")
    @time_trigger("cron(* * * * * */15)")
    def update_print_todo_list():
        # Lock doesn't always work (for some reason) when multiple calls are
        # made at the exact same time. So we will utilize the aloha method to
        # alleviate race conditions. In the worse case, tickets get printed
        # multiple times.
        task.sleep(random.randrange(0, 100) * 0.001)
        async with lock:
            print_todo_list_tickets(entity_id=f"todo.{todo_list}")
            task.sleep(0.8)

    return update_print_todo_list


# Set up automatic printing of todo list tickets.
t1 = update_print_todo_list_factory("isaac_s_to_do_list")
