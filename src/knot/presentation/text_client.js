// Stable CommonJS entry point for local text clients. The browser uses the same engines.
'use strict';
const questions = require('./library_question_model.js');
const pattern = require('./library_question_pattern.js');
const { select } = require('./library_sparql.js');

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
});
