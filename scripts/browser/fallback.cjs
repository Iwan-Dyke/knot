/** @param {BrowserPage} page */
function blockAcceleration(page) {
  return page.addInitScript(() => {
    window.Worker = new Proxy(Worker, {
      construct() {
        throw new Error('Worker blocked');
      },
    });
    const canvas = HTMLCanvasElement.prototype;
    canvas.getContext = new Proxy(canvas.getContext, {
      apply(target, context, args) {
        return args[0].startsWith('webgl') ? null : Reflect.apply(target, context, args);
      },
    });
  });
}

module.exports = { blockAcceleration };
