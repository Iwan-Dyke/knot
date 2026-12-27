// Stable CommonJS entry point for local text clients. The browser uses the same engines.
'use strict';
const questions = require('./library_question_model.js');
const pattern = require('./library_question_pattern.js');
const { select } = require('./library_sparql.js');
const forces = require('./library_forces.js');

/**
 * @param {Float32Array} world
 * @param {Uint32Array} links
 * @param {{aspect?:number}} options
 */
function createForces(world, links, { aspect = 1 } = {}) {
  if (!(world instanceof Float32Array) || !(links instanceof Uint32Array)) {
    throw new TypeError('Invalid motion geometry');
  }
  const count = world.length / 2;
  if (
    !Number.isInteger(count) ||
    count < 1 ||
    !world.every(Number.isFinite) ||
    links.length % 2 ||
    links.some((i) => i >= count) ||
    !Number.isFinite(aspect) ||
    aspect <= 0
  ) {
    throw new TypeError('Invalid motion geometry');
  }
  const step = forces(world, links, { aspect });
  /** @param {number} spacing @param {DragPin|null} [pin] */
  return function advance(spacing, pin) {
    if (!Number.isFinite(spacing) || spacing <= 0) throw new TypeError('Invalid motion spacing');
    if (
      pin &&
      (!Number.isInteger(pin.index) ||
        pin.index < 0 ||
        pin.index >= count ||
        !Number.isFinite(pin.x) ||
        !Number.isFinite(pin.y))
    )
      throw new TypeError('Invalid motion pin');
    return step(spacing, pin);
  };
}

module.exports = Object.freeze({
  contract: 'knot.text/1',
  questions: Object.freeze({
    create: questions.create,
    verb: questions.verb,
    objectKey: questions.objectKey,
    passage: questions.passage,
    findChoices: questions.findChoices,
  }),
  pattern: Object.freeze({
    valid: pattern.valid,
    remove: pattern.remove,
    preset: pattern.preset,
    maxSteps: pattern.maxSteps,
    matchesReview: pattern.matchesReview,
  }),
  select,
  createForces,
});
