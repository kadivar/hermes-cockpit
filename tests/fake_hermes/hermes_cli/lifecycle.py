"""The recorded hook dispatch entry: plugin hooks are invoked by name with keywords. No plugin is loaded here."""


def invoke_hook(hook_name, **kwargs):
    return []
