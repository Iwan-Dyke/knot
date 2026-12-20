/* Both viewers render untrusted labels and evidence as literal text. */
const ViewerDOM = (() => {
  /** @template {string} K @param {K} id */
  const byId = (id) => /** @type {ViewerElement<K>} */ (document.getElementById(id));
  /**
   * @template {keyof HTMLElementTagNameMap} K
   * @param {K} tag
   * @param {string} [text]
   * @param {string} [className]
   */
  const element = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  /** @param {string} text @param {(event:MouseEvent)=>void} action */
  const button = (text, action) => {
    const el = element('button', text);
    el.type = 'button';
    el.addEventListener('click', action);
    return el;
  };
  return { byId, element, button };
})();
