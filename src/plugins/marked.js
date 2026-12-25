// tar-simditor-markdown was written for marked 0.3 and expects the function itself, see the alias in webpack.base.conf.js.
// CommonJS because it is loaded with require()
const marked = require('marked/marked.min.js').marked

// the same as utils/xss_filter.py of the backend, which cleans the text again when it is saved
const TAGS = ['a', 'img', 'br', 'strong', 'b', 'code', 'pre', 'p', 'div', 'em', 'span', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'blockquote', 'ul', 'ol', 'tr', 'th', 'td', 'hr', 'li', 'u', 's', 'table', 'thead', 'tbody', 'caption', 'small', 'q',
  'sup', 'sub', 'font', 'del', 'i']
const ATTRIBUTES = ['style', 'class', 'name', 'src', 'width', 'height', 'alt', 'align', 'href', 'target', 'rel', 'title',
  'border', 'cellpadding', 'cellspacing', 'color', 'colspan', 'rowspan']

function list (nodes) {
  return [].slice.call(nodes)
}

// The editor puts the result into the page at once, where <img onerror> of a text by somebody else would run
function clean (html) {
  const body = new window.DOMParser().parseFromString(html, 'text/html').body
  list(body.querySelectorAll('*')).forEach(el => {
    if (TAGS.indexOf(el.tagName.toLowerCase()) === -1) {
      el.parentNode.replaceChild(document.createTextNode(el.textContent), el)
      return
    }
    list(el.attributes).forEach(attr => {
      const isLink = attr.name === 'href' || attr.name === 'src'
      // browsers ignore whitespace and control characters in the scheme
      const script = isLink && /^(javascript|vbscript|data:(?!image\/))/i.test(attr.value.replace(/[\u0000-\u0020]/g, ''))
      if (ATTRIBUTES.indexOf(attr.name) === -1 || script) {
        el.removeAttribute(attr.name)
      }
    })
  })
  return body.innerHTML
}

module.exports = function (text) {
  return clean(marked(text))
}
