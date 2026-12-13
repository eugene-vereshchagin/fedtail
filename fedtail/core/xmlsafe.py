"""XML from someone else's server, parsed without what makes XML dangerous: no DTD at all.

Used for WebDAV listings and RSS/Atom feeds. A DTD means entities to expand (the billion
laughs) or to fetch (XXE); neither a multistatus nor a feed needs one.
"""
import xml.etree.ElementTree as ET
from xml.parsers import expat


def fromstring(body):
    """The root element of `body` (bytes or str); ET.ParseError for broken XML, and for
    any DTD or entity declaration (expat looks first and stops at it)."""
    def refused(*_a):
        raise ET.ParseError("a DTD in the document")
    look = expat.ParserCreate()
    look.StartDoctypeDeclHandler = refused
    look.EntityDeclHandler = refused
    try:
        look.Parse(body, True)
    except expat.ExpatError as e:
        raise ET.ParseError(str(e)) from e
    # no DTD in it (above): nothing left for defusedxml to defuse
    return ET.fromstring(body)  # noqa: S314  # nosec B314
