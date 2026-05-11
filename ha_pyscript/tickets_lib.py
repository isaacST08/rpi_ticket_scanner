from enum import StrEnum
import hashlib
import json
import logging
from typing import Any, cast, TYPE_CHECKING, Callable

if TYPE_CHECKING:
    service: Any = None
    event_trigger: Any = None
    time_trigger: Any = None
    state_trigger: Any = None

    log = logging.getLogger()

    class shell_command:
        print_ticket: Callable[..., None] = lambda: None

    class todo:
        update_item: Callable[..., None] = lambda: None
        add_item: Callable[..., None] = lambda: None
        get_items: Callable[..., dict[str, dict[str, list[dict[str, Any]]]]] = (
            lambda: {}
        )

    class shopping_list:
        remove_item: Callable[..., None] = lambda: None
        sort: Callable[..., None] = lambda: None
        clear_completed_items: Callable[..., None] = lambda: None

    class homeassistant:
        update_entity: Callable[..., None] = lambda: None

    class calendar:
        get_events: Callable[..., dict[str, dict[str, list[dict[str, Any]]]]] = (
            lambda: {}
        )

    class task:
        sleep: Callable[..., None] = lambda: None
        create: Callable[..., int] = lambda: 0
        wait: Callable[..., None] = lambda: None

    class pyscript:
        calendar_to_todos: Callable[..., None] = lambda: None
        print_university_tickets: Callable[..., None] = lambda: None

    class state:
        names: Callable[..., list[str]] = lambda: []


# **=======================================**
# ||          <<<<< OPTIONS >>>>>          ||
# **=======================================**

# The size of each bit of the QR code in milli-pixels. The pixels match the
# width of the escpos printer.
UID_CODE_BIT_SIZE = 8000

# **=========================================**
# ||          <<<<< CONSTANTS >>>>>          ||
# **=========================================**


class ItemStatus(StrEnum):
    COMPLETED = "completed"
    NEEDS_ACTION = "needs_action"


# **=================================================**
# ||          <<<<< UTILITY FUNCTIONS >>>>>          ||
# **=================================================**


def safe_int(value: Any, default: int):
    """
    Converts a value into its integer form with a fallback in case of
    failure.
    """
    try:
        return int(value)
    except:
        return default


def safe_int_dict(obj: dict[Any, Any], key: str, default: int):
    """
    Gets a value from a dictionary and converts it to an integer. Uses the
    provided default if either the dictionary does not have the provided key or
    the integer conversion fails.
    """
    return safe_int(obj.get(key, default), default)


def remove_suffix(
    text: str, suffix: str | list[str], case_sensitive: bool = True
) -> str:
    """
    Removes a suffix, or suffixes, from a string.

    Parameters
    ----------
    text : str
        The source string that will have the suffix(es) removed from it.
    suffix : str | list[str]
        The suffix or list of suffixes that will be removed from `text`. If a
        list of suffixes are provided, only the first match will be removed.
    case_sensitive : bool
        Whether the suffix being removed should be matched as case sensitive or
        not.

    Returns
    -------
    str
        The result of `text` with the suffix (or first matching suffix if a
        list was provided) removed.
    """
    if type(suffix) == str:
        suffix = [suffix]

    for s in suffix:
        if case_sensitive:
            if text.endswith(s):
                return text[: -len(s)]
        else:
            if text.lower().endswith(s.lower()):
                return text[: -len(s)]

    return text


def prep_json_str(text: str) -> str:
    """
    Prepares a string to be parsed as JSON by removing characters until the
    first and last characters of the string are "{" and "}" respectively.
    """
    # Remove prefix characters until the first "{" is found.
    while len(text) > 0 and text[0] != "{":
        text = text[1:]
    # Remove suffix characters until the last "}" is found.
    while len(text) > 0 and text[-1] != "}":
        text = text[:-2]

    # Ensure that something exists for JSON to parse.
    if len(text) < 2:
        text = "{}"

    return text


def parse_item_due(
    item: dict[str, Any], extra_data: dict[str, Any] | None = None
) -> tuple[str | None, str | None]:
    """
    Parses the due date and time from a to-do list item.

    Parameters
    ----------
    item : dict
        The to-do list item to parse.
    extra_data : dict
        Extra data pertaining to the to-do list item.

    Returns
    -------
    tuple[str | None, str | None]
        A 2-tuple of optional strings representing the parsed due date and due
        time, respectively.
    """
    due_date: str | None = None
    due_time: str | None = None

    # Parse from the "due" entry of the item, if available.
    if "due" in item and len(item["due"]) > 0:
        due_components = item["due"].split("T", 1)
        due_date = due_components[0]

        if len(due_components) > 1 and len(due_components[1]) >= 5:
            due_time = due_components[1][:5]
        elif extra_data is not None and "due_time" in extra_data:
            due_time = str(extra_data["due_time"])

    # If the "due" entry does not exist for the item, or is blank, then try and
    # get the due date and time from the extra data.
    elif extra_data is not None:
        if "due_date" in extra_data:
            due_date = str(extra_data["due_date"])
        if "due_time" in extra_data:
            due_time = str(extra_data["due_time"])

    return (due_date, due_time)


def parse_todo_item_description(
    item: dict[str, Any] | str,
) -> tuple[str | None, dict[str, Any]]:
    """
    Parses the description of a to-do list item into the main description and
    any extra data pertaining to the item.

    Parameters
    ----------
    item : dict | str
        The item or description to parse. If a dictionary is provided, then a
        "description" entry will attempted to be collected from it and that
        will be parsed. If a string is provided, then that string will be
        parsed directly.

    Returns
    -------
    tuple[str | None, dict[str, Any]]
        A 2-tuple composed of the plain description as a string and the extra
        data as a dictionary, respectively.
    """
    description: str | None = None
    extra_data = {}

    raw_description: str = (
        str(item.get("description", "")) if type(item) == dict else str(item)
    ).rstrip()

    # If the description starts with a "{", then it is assumed that it
    # starts with extra information about the item.
    if len(raw_description) > 0:
        if raw_description.endswith(("}", "-->")):
            # Split the description based on the last blank line.
            description_components = raw_description.rsplit("\n\n", 1)

            # If the description could not be split, try and split it by the
            # comment start, if available.
            if len(description_components) < 2 and raw_description.endswith("-->"):
                description_components = raw_description.rsplit("\n<!--", 1)
                if len(description_components) > 1:
                    description_components[1] = f"<!--{description_components[1]}"

            # If there are two parts, those parts are the description and then
            # the extra data.
            if len(description_components) > 1:
                description = remove_suffix(
                    description_components[0].strip(), "\n\n---"
                )
                extra_data_str = prep_json_str(description_components[1])
            # If there is only one component, it is just the extra data.
            else:
                extra_data_str = prep_json_str(raw_description)

            # Load the extra data as a JSON formatted string.
            extra_data = cast(dict[str, Any], json.loads(extra_data_str))
        else:
            description = raw_description

    return (description, extra_data)


def merge_todo_item_description(
    description: str | None, extra_data: dict[str, Any]
) -> str:
    """
    Merges a items plain description and extra data back into a single string.

    Parameters
    ----------
    description : str | None
        An optional string that will be used as the plain description for the
        item.
    extra_data : dict
        A dictionary of extra data that pertains to the item.

    Returns
    -------
    str
        A string of the merged elements, correctly formatted.
    """
    description_component: str = (
        f"{description}\n\n"
        if type(description) == str and len(description) > 0
        else ""
    )
    extra_data_component: str = json.dumps(extra_data, indent=2, sort_keys=True)

    return f"{description_component}<!--\n{extra_data_component}\n-->"


def print_ticket(
    ticket_type: str | None = None,
    title: str | None = None,
    extra_content: str | None = None,
    sub_title: str | None = None,
    due_date: str | None = None,
    due_time: str | None = None,
    uid: str | None = None,
    revision: int = 1,
):
    """
    Prints a ticket to the pre-defined escpos printer.

    Parameters
    ----------
    ticket_type : str | None
        The type of the ticket, this is the content in the big box at the top.
    title : str | None
        The title of the ticket, renders just below the ticket type.
    extra_content : str | None
        The extra content for the ticket, renders at the bottom of the ticket.
        Rendered in typst markdown format.
    sub_title : str | None
        The sub-title of the ticket, renders just below the main ticket title.
    due_date : str | None
        The date the ticket is due, in ISO format.
    due_time : str | None
        The time the ticket is due, in 24-hour format.
    uid : str | None
        The UID for the ticket, takes the form of a QR-code at the bottom
        center of the ticket. If `extra_content` is not `None`, then the extra
        content will be wrapped around this QR-code and the code will be pushed
        to the bottom right.
    revision : int
        The revision number of the ticket. Defaults to 1. Is only printed on
        the ticket if the revision is 2 or greater.
    """
    # The first 3 args are positional. Set them if not None, unless a following
    # positional arg is set.
    extra_content_arg = (
        f'"{extra_content.replace('"', '\\"')}"' if extra_content is not None else ""
    )
    title_arg = (
        f'"{title.replace('"', '\\"')}"'
        if title is not None
        else ('""' if extra_content_arg != "" else "")
    )
    ticket_type_arg = (
        f'"{ticket_type.replace('"', '\\"')}"'
        if ticket_type is not None
        else ('""' if extra_content_arg != "" else "")
    )

    sub_title_arg = (
        f'-s "{sub_title.replace('"', '\\"')}"' if sub_title is not None else ""
    )
    due_date_arg = (
        f'-d "{due_date}"' if due_date is not None and len(due_date) == 10 else ""
    )
    due_time_arg = (
        f'-t "{due_time}"' if due_time is not None and len(due_time) == 5 else ""
    )
    uid_arg = f'-u "{uid}" -b {UID_CODE_BIT_SIZE}' if uid is not None else ""

    args = f'{ticket_type_arg} {title_arg} {extra_content_arg} {sub_title_arg} {due_date_arg} {due_time_arg} {uid_arg} -r "{revision}"'

    shell_command.print_ticket(args=args)


# **=======================================**
# ||          <<<<< CLASSES >>>>>          ||
# **=======================================**


class TodoItem:

    def __init__(self, raw_item: dict[str, Any]):
        self.uid: str
        self.status: ItemStatus
        self.description: str | None
        self.extra_data: dict[str, Any]
        self.state: dict[str, Any]
        self.revision: int
        self.summary: str
        self.due_date: str | None
        self.due_time: str | None

        self.uid = str(raw_item.get("uid", ""))
        self.status = ItemStatus(raw_item.get("status", ItemStatus.NEEDS_ACTION))

        # Parse the item description into its components.
        (self.description, self.extra_data) = parse_todo_item_description(raw_item)

        # Get the current state from the extra data.
        if "state" in self.extra_data:
            self.state = self.extra_data["state"]
        else:
            self.state = {}
            self.extra_data["state"] = self.state

        # Parse the revision from the extra data state.
        self.revision = safe_int_dict(self.state, "revision", 0)
        increment_revision = False

        # Determine if the description was updated.
        desc_hash = hashlib.shake_128(
            bytes(str(self.description), encoding="UTF-8")
        ).hexdigest(10)
        if self.state.get("desc_hash", "") != desc_hash:
            self.state["desc_hash"] = desc_hash
            increment_revision = True

        # Get the item summary.
        self.summary = str(raw_item.get("summary", None))
        if self.state.get("summary", None) != raw_item.get("summary", None):
            self.state["summary"] = str(raw_item.get("summary", None))
            increment_revision = True

        # Get the item due date and time.
        (self.due_date, self.due_time) = parse_item_due(
            raw_item, extra_data=self.extra_data
        )

        # Check if the due date or time changed.
        for s, v in (("due_date", self.due_date), ("due_time", self.due_time)):
            if self.state.get(s, None) != v:
                self.state[s] = v
                increment_revision = True
            if s in self.extra_data:
                self.extra_data[s] = v

        # Increment the revision if something changed.
        self.revision += int(increment_revision)
        self.state["revision"] = self.revision

        # Ensure that the state includes the revision currently printed.
        if "revision_printed" not in self.state:
            self.state["revision_printed"] = 0

    def needs_printing(self) -> bool:
        return (
            self.state.get("revision_printed", -1) < self.revision
            and self.extra_data.get("do_print", True) is True
            and self.status == ItemStatus.NEEDS_ACTION
        )


class TodoList:

    def __init__(self, entity_id: str):
        # Get the raw items list.
        raw_items: list[dict[str, Any]] = todo.get_items(
            entity_id=entity_id, return_response=True, blocking=True
        )[entity_id]["items"]

        # Convert the list into known objects.
        self.items: list[TodoItem] = []
        for raw_item in raw_items:
            self.items.append(TodoItem(raw_item))
