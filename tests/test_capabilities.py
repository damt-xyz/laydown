"""
The UI/engine contract (ROADMAP.md Phase 3).

0.2.0's central defect: the Layout tab collected booklet modes, right-to-left,
signatures and page creep, and the engine ignored every one of them. Nothing was
wrong with either half in isolation — the bug lived in the gap between them, where
no test could see it.

These tests are that gap. They are the reason the defect cannot come back.
"""

import os
from dataclasses import fields as dataclass_fields

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from laydown.engine.capabilities import (
    HONOURED, NOT_IMPLEMENTED, model_paths, resolve, assign,
    MARK_HONOURED, MARK_NOT_IMPLEMENTED,
    PREPROCESSOR_HONOURED, PREPROCESSOR_NOT_IMPLEMENTED,
)
from laydown.engine.data_model import (
    LayoutType, MarkItem, MarkType, NUP_CUSTOM, PreprocessorStep, PreprocessorType, Project,
)
from laydown.ui.schema import (
    MARK_CONTROLS, MARK_NOTES, SCHEMA, STEP_CONTROLS, STEP_NAMES, STEP_NOTES, ControlType,
    all_controls, all_sections, all_targets, defaults, effective, is_visible,
)


class TestEveryControlIsBackedByTheEngine:
    def test_no_control_promises_something_the_engine_ignores(self):
        offenders = sorted(set(all_targets()) - HONOURED)
        assert not offenders, (
            "these controls edit settings the engine does not read, so the user would "
            f"set them and nothing would happen: {offenders}"
        )

    def test_unimplemented_settings_are_not_offered(self):
        offered = sorted(set(all_targets()) & NOT_IMPLEMENTED)
        assert not offered, (
            f"these settings are declared unimplemented but the UI shows them: {offered}"
        )

    def test_every_control_target_exists_on_the_project(self):
        project = Project()
        for target in all_targets():
            resolve(project, target)  # raises AttributeError if the path is a typo

    def test_a_control_can_actually_write_its_target(self):
        project = Project()
        for control in all_controls():
            if control.type is ControlType.COLLECTION:
                continue
            assign(project, control.target, control.default)
            assert resolve(project, control.target) == control.default


class TestEverySettingIsClassified:
    def test_no_setting_escapes_classification(self):
        # The rule that makes the contract hold over time: adding a field to the data
        # model fails here until someone decides, in public, whether the engine
        # honours it. That decision is what 0.2.0 never had to make.
        unclassified = sorted(model_paths() - HONOURED - NOT_IMPLEMENTED)
        assert not unclassified, (
            "these model settings are neither HONOURED nor NOT_IMPLEMENTED — classify "
            f"them in engine/capabilities.py: {unclassified}"
        )

    def test_classified_settings_all_exist(self):
        project = Project()
        for path in sorted(HONOURED | NOT_IMPLEMENTED):
            resolve(project, path)

    def test_the_two_sets_do_not_overlap(self):
        assert not (HONOURED & NOT_IMPLEMENTED)


class TestSchemaShape:
    def test_control_defaults_match_the_model_defaults(self):
        # The panel's reset must land on the same value a fresh Project has, or
        # "reset" quietly means "change".
        project = Project()
        for control in all_controls():
            if control.type is ControlType.COLLECTION:
                continue
            assert control.default == resolve(project, control.target), (
                f"{control.target}: schema default {control.default!r} != model default "
                f"{resolve(project, control.target)!r}"
            )

    def test_targets_are_unique(self):
        targets = all_targets()
        assert len(targets) == len(set(targets)), "a setting is edited by two controls"

    def test_sections_are_named_for_what_they_edit(self):
        # Toolcraft's rule: a section title names the thing, so the label beside a
        # control can stay short without becoming ambiguous.
        banned = {"settings", "options", "controls", "general", "misc", "other"}
        for section in all_sections():
            assert section.title.lower() not in banned, f"vague section title: {section.title}"
            assert section.entity, f"{section.title} does not say what it edits"

    def test_sections_stay_small_enough_to_read(self):
        for section in all_sections():
            assert 1 <= len(section.controls) <= 7, (
                f"{section.title} has {len(section.controls)} controls; split it"
            )

    def test_section_titles_are_unique(self):
        titles = [s.title for s in all_sections()]
        assert len(titles) == len(set(titles))

    def test_switch_labels_do_not_say_enable(self):
        # The switch already communicates on/off.
        for control in all_controls():
            if control.type is ControlType.SWITCH:
                assert not control.label.lower().startswith("enable"), control.label

    def test_segmented_controls_stay_compact(self):
        for control in all_controls():
            if control.type is not ControlType.SEGMENTED:
                continue
            assert len(control.options) <= 4, f"{control.target}: too many segments"
            for _, text in control.options:
                assert len(text) <= 14, f"{control.target}: segment label {text!r} too long"

    def test_choice_controls_offer_choices(self):
        for control in all_controls():
            if control.type in (ControlType.SEGMENTED, ControlType.SELECT):
                assert len(control.options) >= 2, f"{control.target} has nothing to choose"

    def test_descriptions_add_meaning_beyond_the_label(self):
        for control in all_controls():
            if not control.description:
                continue
            assert control.description.lower() != control.label.lower()
            assert len(control.description) > len(control.label), control.target

    def test_every_tab_has_sections(self):
        for tab in SCHEMA:
            assert tab.sections, f"{tab.name} is empty"


class TestVisibility:
    def test_visibility_conditions_point_at_real_controls(self):
        targets = set(all_targets())
        for item in list(all_controls()) + list(all_sections()):
            if item.visible_when is not None:
                for condition in (item.visible_when, *item.visible_when.alternatives):
                    assert condition.target in targets, (
                        f"visible_when refers to {condition.target}, which no control owns"
                    )

    def test_booklet_controls_are_hidden_for_n_up(self):
        from laydown.engine.data_model import LayoutType
        values = defaults()
        values["layout.layout_type"] = LayoutType.NUP
        booklet = next(s for s in all_sections() if s.title == "Booklet")
        assert not is_visible(booklet, values)

    def test_booklet_controls_appear_for_a_booklet(self):
        from laydown.engine.data_model import LayoutType
        values = defaults()
        values["layout.layout_type"] = LayoutType.BOOKLET
        booklet = next(s for s in all_sections() if s.title == "Booklet")
        assert is_visible(booklet, values)

    def test_signature_size_only_shows_for_perfect_binding(self):
        from laydown.engine.data_model import BookletMode
        values = {**defaults(), "layout.layout_type": LayoutType.BOOKLET}
        control = next(c for c in all_controls() if c.target == "layout.signature_sheets")

        values["layout.booklet_mode"] = BookletMode.SADDLE_STITCH
        assert not is_visible(control, values)
        values["layout.booklet_mode"] = BookletMode.PERFECT_BOUND
        assert is_visible(control, values)

    def test_custom_sheet_size_only_shows_for_the_custom_preset(self):
        values = defaults()
        control = next(c for c in all_controls() if c.target == "sheet.custom_width_mm")
        assert not is_visible(control, values)
        values["sheet.preset"] = "Custom"
        assert is_visible(control, values)

    def test_creep_amounts_only_show_when_compensating(self):
        values = {**defaults(), "layout.layout_type": LayoutType.BOOKLET}
        control = next(c for c in all_controls() if c.target == "layout.creep_outer_mm")
        assert not is_visible(control, values)
        values["layout.creep_enabled"] = True
        assert is_visible(control, values)


# ── the per-item contract: marks and page steps ─────
#
# "marks" and "preprocessors" are lists, so the dotted-path contract above
# can only see them as wholes. The tables in capabilities.py classify every
# field of every item, per item type, and what the editors offer per type is
# declared in ui/schema.py — these tests hold one against the other.


def _field_names(cls) -> set:
    return {f.name for f in dataclass_fields(cls)}


class TestEveryItemFieldIsClassified:
    def test_every_mark_field_is_classified_for_every_mark_type(self):
        names = _field_names(MarkItem)
        for t in MarkType:  # a missing key raises KeyError — by design
            honoured, missing = MARK_HONOURED[t], MARK_NOT_IMPLEMENTED[t]
            assert honoured <= names and missing <= names, f"unknown field name under {t.name}"
            assert honoured | missing == names, f"{t.name}: unclassified mark fields"
            assert not honoured & missing, f"{t.name}: field in both tables"

    def test_every_preprocessor_field_is_classified_for_every_preprocessor_type(self):
        names = _field_names(PreprocessorStep)
        for t in PreprocessorType:
            honoured, missing = PREPROCESSOR_HONOURED[t], PREPROCESSOR_NOT_IMPLEMENTED[t]
            assert honoured <= names and missing <= names, f"unknown field name under {t.name}"
            assert honoured | missing == names, f"{t.name}: unclassified preprocessor fields"
            assert not honoured & missing, f"{t.name}: field in both tables"


class TestTheEditorsOnlyOfferHonouredFields:
    @pytest.mark.parametrize("controls,honoured,cls", [
        (MARK_CONTROLS, MARK_HONOURED, MarkItem),
        (STEP_CONTROLS, PREPROCESSOR_HONOURED, PreprocessorStep),
    ])
    def test_nothing_offered_is_ignored(self, controls, honoured, cls):
        for kind, offered in controls.items():
            targets = {c.target for c in offered}
            assert targets <= _field_names(cls), f"{kind.name}: no such field"
            assert targets <= honoured[kind], (
                f"{kind.name} offers {targets - honoured[kind]}, which the engine does not "
                "read for that type")

    @pytest.mark.parametrize("controls,honoured,kind_field", [
        (MARK_CONTROLS, MARK_HONOURED, "mark_type"),
        (STEP_CONTROLS, PREPROCESSOR_HONOURED, "type"),
    ])
    def test_nothing_honoured_is_hidden(self, controls, honoured, kind_field):
        # The other direction: until 0.4.8 the engine read a line weight and a patch
        # size that no part of the app let anyone set.
        for kind, offered in controls.items():
            missing = honoured[kind] - {c.target for c in offered} - {kind_field, "enabled"}
            assert not missing, f"{kind.name} honours {missing}, but the editor hides it"

    def test_every_mark_and_every_working_step_is_offered(self):
        assert set(MARK_CONTROLS) == set(MarkType) == set(MARK_NOTES)
        working = {k for k in PreprocessorType if "type" in PREPROCESSOR_HONOURED[k]}
        assert set(STEP_CONTROLS) == working == set(STEP_NAMES) == set(STEP_NOTES)


class TestHiddenSettingsDoNotAct:
    """What the panel does not show must not shape the job."""

    def test_rows_left_over_from_a_custom_grid_are_ignored(self):
        values = {**defaults(), "layout.nup": 4, "layout.rows": 3, "layout.cols": 5}
        assert effective(values)["layout.rows"] == 0

    def test_they_count_while_the_custom_grid_is_chosen(self):
        values = {**defaults(), "layout.nup": NUP_CUSTOM, "layout.rows": 3, "layout.cols": 5}
        assert effective(values)["layout.rows"] == 3

    def test_a_condition_on_a_hidden_control_does_not_count(self):
        values = {**defaults(), "layout.layout_type": LayoutType.BOOKLET,
                  "layout.nup": NUP_CUSTOM, "layout.rows": 3, "layout.double_sided": True}
        assert effective(values)["layout.rows"] == 0
        assert effective(values)["layout.double_sided"] is False

    def test_either_of_two_reasons_shows_the_sheet_turn(self):
        turn = next(c for c in all_controls() if c.target == "layout.sheet_turn")
        values = defaults()
        assert not is_visible(turn, values)
        assert is_visible(turn, {**values, "layout.double_sided": True})
        assert is_visible(turn, {**values, "layout.layout_type": LayoutType.BOOKLET})
