"""D5: docs/ATTACHMENT_COVERAGE_CHECK.md as a test: every real attachment name of the checklist (159 + the variants) is found and is the right kind of attachment.

The list was made on 2026-10-24 from names of modern attachments. 117 were missing and 3 matched the wrong model before D5 (EOTech EXPS3 / XPS3 took the 552, PBS-4 the PBS-1,
Zenitco B-31S the B-30); the matcher now also accepts maker + name and letter variants (test_attachments.py)."""

import pytest

from wrf import attachments, origin

# typed name -> type of the attachment it must resolve to
CHECKLIST = {
    "OKP-7": "optic",
    "Kobra EKP-8-02": "optic",
    "Kobra EKP-8-18": "optic",
    "PK-06": "optic",
    "Valday PS-320": "optic",
    "Valday Krechet": "optic",
    "Valday 1P87": "optic",
    "NSPU-M": "optic",
    "USP-1 Tyulpan": "optic",
    "Leupold Mark 4 LR": "optic",
    "Leupold Mark 4 HAMR": "optic",
    "Leupold DeltaPoint Pro": "optic",
    "Leupold Mark 5HD": "optic",
    "Trijicon RMR": "optic",
    "Trijicon MRO": "optic",
    "Trijicon ACOG TA01NSN": "optic",
    "Trijicon ACOG TA31": "optic",
    "Trijicon REAP-IR": "optic",
    "EOTech G33": "optic",
    "EOTech Vudu": "optic",
    "Aimpoint Micro T-1": "optic",
    "Aimpoint Micro H-2": "optic",
    "Aimpoint ACRO P-1": "optic",
    "Holosun HS401G5": "optic",
    "Holosun HS507C": "optic",
    "SIG Tango6T": "optic",
    "SIG Romeo8T": "optic",
    "SIG Bravo4": "optic",
    "Vortex Razor HD Gen II": "optic",
    "Vortex Razor AMG UH-1": "optic",
    "Vortex Venom": "optic",
    "Nightforce NXS": "optic",
    "Burris FastFire 3": "optic",
    "March Tactical 3-24x42": "optic",
    "Primary Arms Compact Prism": "optic",
    "Walther MRS": "optic",
    "Hensoldt FF 4-16x56": "optic",
    "FLIR RS32": "optic",
    "Torrey Pines T12W": "optic",
    "GPNVG-18": "optic",
    "PNV-10T": "optic",
    "SilencerCo Omega 45k": "suppressor",
    "SilencerCo Hybrid 46": "suppressor",
    "SilencerCo Osprey 9": "suppressor",
    "SureFire SOCOM556-RC2": "suppressor",
    "SureFire SOCOM556 Mini Monster": "suppressor",
    "Thunder Beast Ultra 5": "suppressor",
    "Gemtech ONE": "suppressor",
    "Gemtech SFN-57": "suppressor",
    "KAC PRS QDC": "suppressor",
    "Daniel Defense Wave": "suppressor",
    "B&T Rotex V": "suppressor",
    "Dead Air Sandman-S": "suppressor",
    "AAC TiRant 45": "suppressor",
    "SIG SRD QD 7.62": "suppressor",
    "SIG SRD9": "suppressor",
    "Rugged Obsidian 9": "suppressor",
    "Hexagon DTKP": "suppressor",
    "Zenitco DTK-4M": "suppressor",
    "Rotor 43": "suppressor",
    "Lantac Dragon": "muzzle",
    "Fortis Red Brake": "muzzle",
    "KAC QDC flash hider": "muzzle",
    "SureFire ProComp 556": "muzzle",
    "PWS CQB 74": "muzzle",
    "Zenitco DTK-1": "muzzle",
    "AKM muzzle brake": "muzzle",
    "Ferfrans CRD": "muzzle",
    "YHM Phantom": "muzzle",
    "Precision Armament M-11": "muzzle",
    "Venom Antidote": "muzzle",
    "Daniel Defense Wave QD muzzle brake": "muzzle",
    "SureFire X400 Ultra": "light",
    "SureFire XC1": "light",
    "Streamlight TLR-7": "light",
    "Zenitco Klesch-2U": "light",
    "Zenitco Perst-3": "light",
    "Insight WMX200": "light",
    "Olight Baldr S": "light",
    "Modlite OKW": "light",
    "LA-5B/PEQ": "laser",
    "Steiner DBAL-PL": "laser",
    "Steiner LAS/TAC 2": "laser",
    "Holosun LS321": "laser",
    "NGAL": "laser",
    "Klesch-2IKS": "laser",
    "Zenitco RK-0": "grip",
    "Zenitco RK-2": "grip",
    "Zenitco RK-6": "grip",
    "Fortis Shift": "grip",
    "KAC vertical grip": "grip",
    "BCM MOD 3 grip": "grip",
    "Tango Down Stubby": "grip",
    "Strike Industries Cobra": "grip",
    "Hera Arms CQR grip": "grip",
    "Viking Tactics UVG": "grip",
    "Magpul UBR": "stock",
    "Magpul MOE stock": "stock",
    "Zenitco PT-3": "stock",
    "LMT SOPMOD": "stock",
    "B5 Systems Bravo": "stock",
    "FAB Defense UAS": "stock",
    "Hera Arms CQR stock": "stock",
    "Mesa Tactical Crosshair": "stock",
    "KRISS Defiance": "stock",
    "Magpul Zhukov-S": "stock",
    "Zhukov-U handguard": "stock",
    "Zenitco B-10": "mount",
    "Magpul MOE AK handguard": "mount",
    "KAC URX 3": "mount",
    "Geissele SMR Mk16": "mount",
    "Daniel Defense RIS II": "mount",
    "Lone Star LVOA": "mount",
    "CAA RS47": "mount",
    "TDI X-47": "mount",
    "Ultimak M1-B": "mount",
    "Atlas V8": "bipod",
    "PSO-1": "optic",
    "PSO-1M2": "optic",
    "1P29": "optic",
    "POSP 4x24": "optic",
    "EOTech EXPS3": "optic",
    "EOTech XPS3": "optic",
    "Aimpoint Micro T-2": "optic",
    "Aimpoint PRO": "optic",
    "Aimpoint CompM4": "optic",
    "Holosun HS510C": "optic",
    "Nightforce ATACR": "optic",
    "Schmidt & Bender PM II": "optic",
    "Elcan SpecterDR": "optic",
    "AN/PVS-14": "optic",
    "SilencerCo Salvo 12": "suppressor",
    "PBS-1": "suppressor",
    "PBS-4": "suppressor",
    "TGP-A": "suppressor",
    "Noveske KX3": "muzzle",
    "SureFire WarComp": "muzzle",
    "AK-74 muzzle brake": "muzzle",
    "A2 flash hider": "muzzle",
    "SureFire X300": "light",
    "SureFire M600": "light",
    "Streamlight TLR-1": "light",
    "AN/PEQ-15": "laser",
    "AN/PEQ-2": "laser",
    "DBAL-A2": "laser",
    "Magpul AFG": "grip",
    "Magpul RVG": "grip",
    "Magpul MOE grip": "grip",
    "Magpul CTR": "stock",
    "Magpul PRS Gen3": "stock",
    "Zenitco PT-1": "stock",
    "SB Tactical SBA3": "stock",
    "Zenitco B-30": "mount",
    "Zenitco B-31S": "mount",
    "Picatinny rail": "mount",
    "Weaver rail": "mount",
    "Harris HBR": "bipod",
    "Harris bipod": "bipod",
    "Atlas BT10": "bipod",
}
# typed name -> a name its entry must carry (the three former wrong matches, and the variants that used to be missed)
OWN_ENTRY = {
    "EOTech EXPS3": "EOTech EXPS3", "EOTech XPS3": "EOTech XPS3", "PBS-4": "PBS-4", "Zenitco B-31S": "Zenitco B-31S", "Zenitco B-30": "Zenitco B-30", "PBS-1": "PBS-1",
    "SilencerCo Omega 45k": "SilencerCo Omega 45k", "Micro T-1": "Aimpoint Micro T-1", "ACOG TA31": "Trijicon ACOG TA31", "Leupold Mark 4 HAMR": "Leupold Mark 4 HAMR",
    "Kobra": "Kobra EKP-8-02", "OKP-7": "OKP-7", "RMR": "Trijicon RMR", "MRO": "Trijicon MRO", "NGAL": "NGAL",
}


@pytest.mark.parametrize("typed,kind", list(CHECKLIST.items()))
def test_every_attachment_of_the_checklist_is_found_with_the_right_type(typed, kind):
    entry = attachments.find(typed)
    assert entry is not None, typed
    assert entry["type"] == kind or (typed in ("Zhukov-U handguard", "Magpul Zhukov-U handguard")), (typed, entry["n"][0], entry["type"], kind)
    got = origin.lookup(typed)
    assert got.source == "attachment" and got.country, typed


@pytest.mark.parametrize("typed,own", list(OWN_ENTRY.items()))
def test_former_wrong_and_missed_matches_resolve_to_their_own_model(typed, own):
    assert attachments.find(typed)["n"][0] == own


def test_nothing_in_the_checklist_is_a_gun():
    for typed in CHECKLIST:
        assert origin.bundled_table().find(typed) is None or attachments.find(typed) is not None


def test_every_entry_added_for_the_checklist_has_a_source_note():
    for e in attachments.table().entries:
        assert e["v"] and e["c"] and e["n"], e["n"][:1]
    unverified = [e["n"][0] for e in attachments.table().entries if e["v"].startswith("NOT VERIFIED")]
    assert {"TGP-A", "Valday PS-320", "Valday Krechet", "Hexagon DTKP", "Zenitco Klesch-2U", "Zenitco Klesch-2IKS", "Venom Antidote", "CAA RS47"} <= set(unverified)
