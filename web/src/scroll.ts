// Keeps a list's selected row in view. `rows` selects every row of the list, `on` the selected one among them.
// The first and last row take their scroller to its very top and end, so headings and notes around the list show too.
export function inView(rows: string, on = '.f', behavior: ScrollBehavior = 'auto') {
  for (const el of document.querySelectorAll<HTMLElement>(rows + on)) {
    let box = el.parentElement
    while (box && !/auto|scroll/.test(getComputedStyle(box).overflowY)) box = box.parentElement
    if (!box) continue
    const all = box.querySelectorAll(rows)
    // Where the row sits in the content, and the room it has: a sticky footer takes its scroll margin from it.
    const top = el.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientTop + box.scrollTop
    const room = box.clientHeight - (parseFloat(el.style.scrollMarginBottom) || 0)
    // A row taller than the list (a long chat turn) shows from its start.
    if (el.offsetHeight > room) el.scrollIntoView({ block: 'start', behavior })
    else if (el === all[0] && top + el.offsetHeight <= room) box.scrollTo({ top: 0, behavior })
    else if (el === all[all.length - 1] && box.scrollHeight - top <= box.clientHeight) box.scrollTo({ top: box.scrollHeight, behavior })
    else el.scrollIntoView({ block: 'nearest', behavior })
  }
}
