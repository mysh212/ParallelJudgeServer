import re
from functools import lru_cache

from submission.models import JudgeStatus


TEMPLATE_BASE = """//PREPEND BEGIN
{}
//PREPEND END

//TEMPLATE BEGIN
{}
//TEMPLATE END

//APPEND BEGIN
{}
//APPEND END"""


@lru_cache(maxsize=100)
def parse_problem_template(template_str):
    prepend = re.findall(r"//PREPEND BEGIN\n([\s\S]+?)//PREPEND END", template_str)
    template = re.findall(r"//TEMPLATE BEGIN\n([\s\S]+?)//TEMPLATE END", template_str)
    append = re.findall(r"//APPEND BEGIN\n([\s\S]+?)//APPEND END", template_str)
    return {"prepend": prepend[0] if prepend else "",
            "template": template[0] if template else "",
            "append": append[0] if append else ""}


@lru_cache(maxsize=100)
def build_problem_template(prepend, template, append):
    return TEMPLATE_BASE.format(prepend, template, append)


def get_user_problem_status(user):
    """Return (status_by_problem_id, solved_ids) from the user's public practice status."""
    if not user or not user.is_authenticated:
        return {}, set()
    profile = user.userprofile
    status = {}
    solved = set()
    for source in (profile.acm_problems_status.get("problems", {}),
                   profile.oi_problems_status.get("problems", {})):
        for key, item in source.items():
            if isinstance(item, dict) and item.get("status") is not None:
                status[str(key)] = item["status"]
                if item["status"] == JudgeStatus.ACCEPTED:
                    solved.add(str(key))
    return status, solved
