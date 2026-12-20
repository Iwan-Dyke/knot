"""Coverage requests copy caller-owned input and preserve criterion order."""

from __future__ import annotations

import pytest

from knot.evaluation.request import CoverageRequest


class TestCoverageRequest:
    def test_mutating_input_or_returned_json_cannot_change_the_request(self):
        criteria = ['urn:criterion:second', 'urn:criterion:first']
        request = CoverageRequest.from_dict(
            {
                'subject': 'urn:subject:example',
                'framework': 'urn:framework:example',
                'framework_revision': 'urn:revision:example',
                'criteria': criteria,
            }
        )

        criteria.reverse()
        output = request.to_dict()
        output['criteria'].clear()

        assert request.criteria == ('urn:criterion:second', 'urn:criterion:first')
        assert CoverageRequest.from_dict(request.to_dict()) == request

    @pytest.mark.parametrize('value', [None, [], 'subject'])
    def test_non_objects_fail_before_field_validation(self, value):
        with pytest.raises(ValueError, match='must be an object'):
            CoverageRequest.from_dict(value)
