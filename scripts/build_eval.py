"""Build notebooks/eval_en.jsonl: questions + relevant page URLs (resolved from URL patterns against data/pages_en.jsonl).

easy = wording close to the page; hard = colloquial terms that never appear on the page (e.g. "job seeker visa").
Usage: python -m scripts.build_eval
"""
import json
import re

from ingest.config import ROOT

M = "migrationsverket.se/en/"
Q = [
    # --- easy: paraphrases using the page's own vocabulary ---
    ("easy", "What are the requirements for a residence permit to look for work or start a business after a second-cycle degree?", [r"look-for-work/look-for-work-or-start-a-business\.html"]),
    ("easy", "How much money per month must I have in the bank to apply for a permit to look for work in Sweden?", [r"look-for-work/look-for-work-or-start-a-business\.html"]),
    ("easy", "How do I apply for a residence permit to run my own business in Sweden?", [r"you-want-to-apply/work/employee-or-self-employed/self-employed-people\.html"]),
    ("easy", "How can I extend my residence permit as a self-employed person?", [r"you-want-to-extend/work/employee-or-self-employed/self-employed-people\.html"]),
    ("easy", "Can I get a residence permit to look for work after completing my studies in Sweden?", [r"look-for-work-after-completing-your-studies-in-sweden"]),
    ("easy", "What are the requirements for a residence permit for higher education?", [M + r"you-want-to-apply/study/higher-education\.html"]),
    ("easy", "How do I apply for a residence permit as a researcher?", [M + r"you-want-to-apply/work/employee-or-self-employed/researchers\.html"]),
    ("easy", "What are the requirements to become a Swedish citizen as an adult?", [r"citizenship-for-adults/citizenship-for-adults\.html"]),
    ("easy", "Who can apply for a permanent residence permit?", [M + r"you-want-to-apply/permanent-residence-permit\.html"]),
    ("easy", "How do I renew my permanent residence permit card?", [r"renew-permanent-residence-permit-card", r"easiertorenewyourpermanentresidencepermitcard"]),
    ("easy", "How can an EU citizen get a certificate of permanent right of residence?", [r"permanent-right-of-residence\.html"]),
    ("easy", "Who is eligible for the working holiday visa for young people?", [r"working-holiday-visa-for-young-people"]),
    ("easy", "How do I apply for an alien's passport?", [r"aliens-passports-and-travel-documents/aliens-passports\.html", r"you-want-to-apply/aliens-passports-and-travel-documents\.html"]),
    ("easy", "Do I need a new work permit if I change employer or profession?", [r"if-you-change-employer-or-profession-or-stop-working"]),
    ("easy", "How do I notify the Swedish Tax Agency that I have moved to Sweden?", [r"individualsandemployees/movingtosweden\."]),
    ("easy", "How do I apply for a coordination number?", [r"coordinationnumbers\."]),
    ("easy", "How do I get a personal identity number?", [r"personalidentitynumbers\."]),
    ("easy", "How do I apply for or renew an ID card from the Swedish Tax Agency?", [r"howtoapplyfororrenewidcard", r"id-cards-for-non-citizens-registered"]),
    ("easy", "How do I apply for approval for F-tax?", [r"approvalforftax"]),
    ("easy", "Who is eligible for parental benefit?", [r"english/parents/when-the-child-is-born/parental-benefit$"]),
    ("easy", "Who can receive child allowance?", [r"english/parents/child-allowance$"]),
    ("easy", "How do I apply for compensation from the unemployment insurance fund?", [r"unemployed---what-happens-now/unemployment-benefit$"]),
    ("easy", "Who can get housing allowance for families with children?", [r"housing-allowance-for-families-with-children"]),
    ("easy", "Who is required to pay application and tuition fees at Swedish universities?", [r"universityadmissions\.se/en/fees-scholarships-residence-permit"]),
    ("easy", "How can I check online if a passport or national ID card is valid?", [r"check-validity-online-for-passports-and-national-id-cards"]),
    # --- hard: colloquial / foreign terms absent from the pages ---
    ("hard", "Does Sweden have a job seeker visa?", [r"look-for-work/look-for-work-or-start-a-business\.html", r"you-want-to-apply/work/look-for-work\.html", r"look-for-work-after-completing-your-studies-in-sweden"]),
    ("hard", "Can I get a startup visa to launch my company in Sweden?", [r"look-for-work/look-for-work-or-start-a-business\.html", r"you-want-to-apply/work/employee-or-self-employed/self-employed-people\.html"]),
    ("hard", "Is there a post-study work visa after I graduate from a Swedish university?", [r"look-for-work-after-completing-your-studies-in-sweden", r"look-for-work/look-for-work-or-start-a-business\.html"]),
    ("hard", "How do I get PR in Sweden?", [M + r"you-want-to-apply/permanent-residence-permit\.html", r"you-have-a-permit-in-sweden/permanent-residence-permit\.html"]),
    ("hard", "What are the rules for naturalization in Sweden?", [r"citizenship-for-adults/citizenship-for-adults\.html"]),
    ("hard", "How do I get a Swedish social security number?", [r"personalidentitynumbers\."]),
    ("hard", "I'm only in Sweden for a few months, what tax ID can I get?", [r"coordinationnumbers\."]),
    ("hard", "Can my girlfriend join me in Sweden while I'm on a work visa?", [r"family-of-an-employee-or-self-employed-person-who-apply-afterwards"]),
    ("hard", "I want to switch jobs, is my visa still valid?", [r"if-you-change-employer-or-profession-or-stop-working"]),
    ("hard", "How much paid maternity leave do I get in Sweden?", [r"english/parents/when-the-child-is-born/parental-benefit$"]),
    ("hard", "Do I get monthly money from the government for my kids?", [r"english/parents/child-allowance$"]),
    ("hard", "Can I get dole money after losing my job?", [r"unemployed---what-happens-now/unemployment-benefit$"]),
    ("hard", "Where can I take free Swedish language classes as a newcomer?", [r"swedish-for-immigrants"]),
    ("hard", "I'm 25, can I get help paying my rent?", [r"housing-allowance-for-young-people"]),
    ("hard", "How do I register as a freelancer for tax?", [r"approvalforftax"]),
    ("hard", "Can I spend a gap year in Sweden and work part time?", [r"working-holiday-visa-for-young-people"]),
    ("hard", "Visa to live with a host family and look after their kids", [r"you-want-to-apply/work/temporary-work-in-sweden/au-pairs\.html"]),
    ("hard", "What is the minimum salary for a Swedish work visa?", [r"a-good-living---maintenance-requirement-for-work-permits"]),
    ("hard", "If I call in sick, who pays me?", [r"english/sick/employee/sickness-benefit$"]),
    ("hard", "Are there fully funded master's programs in Sweden?", [r"si\.se/en/apply/scholarships/$"]),
    ("hard", "I need to travel urgently but have no passport, what can I do?", [r"emergency-aliens-passports"]),
]


def main():
    urls = [json.loads(line)["url"] for line in open(ROOT / "data" / "pages_en.jsonl", encoding="utf-8")]
    out = ROOT / "notebooks" / "eval_en.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for i, (diff, q, pats) in enumerate(Q, 1):
            rel = sorted({u for p in pats for u in urls if re.search(p, u)})
            assert rel, f"no page matches for: {q} {pats}"
            f.write(json.dumps({"id": i, "difficulty": diff, "question": q, "relevant_urls": rel}) + "\n")
    print(f"{len(Q)} questions -> {out}")


if __name__ == "__main__":
    main()
