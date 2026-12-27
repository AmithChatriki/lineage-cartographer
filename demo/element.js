/** Makes an element. Text goes in as text, never as HTML, because names and SQL come from other people's files. */
export function element(tag, attributes = {}, ...children) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith("on")) made.addEventListener(name.slice(2), value);
    else if (value === true) made.setAttribute(name, "");
    else if (value !== false && value != null) made.setAttribute(name, value);
  }
  made.append(...children.filter(child => child));
  return made;
}

/** A table or column name that may break after an underscore or a dot. */
export function breakable(name) {
  return name.split(/(?<=[_.])(?=[^_.])/).flatMap((part, i) => i ? [document.createElement("wbr"), part] : [part]);
}
