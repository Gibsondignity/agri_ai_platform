from django import template


register = template.Library()


@register.simple_tag(takes_context=True)
def query_string(context, **kwargs):
	request = context.get("request")
	if request is None:
		return ""
	params = request.GET.copy()
	for key, value in kwargs.items():
		if value in (None, "", False):
			params.pop(key, None)
		else:
			params[key] = value
	return params.urlencode()


@register.filter
def badge_tone(value, mapping):
	parts = [chunk.strip() for chunk in mapping.split("|") if chunk.strip()]
	lookup = {}
	default = "bg-slate-100 text-slate-700"
	for part in parts:
		key, _, css = part.partition(":")
		if key == "default":
			default = css
		else:
			lookup[key] = css
	return lookup.get(str(value), default)