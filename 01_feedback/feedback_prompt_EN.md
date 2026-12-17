# Independent review request

Copy the text below the divider into a conversation with read access to the repository or attach the feedback archive.

---

Please review this fault-tolerant quantum compilation study of Harvest’s final defer decision. Write your review in English. Use the existing documents and data only. Leave all files unchanged and do not launch experiments.

Read the root `README.md` for the original hypothesis, experiment sequence and current conclusions. Then read `01_feedback/README.md` and the other Korean guides in that folder. Consult `conference/B/B_CODEX_PLAN.md` for the original questions, `conference/B/reports/` for the evidence, and the tables under `conference/B/results/followup/` to check specific claims. Experiments through G2c are complete. G2d is an unexecuted draft at `conference/B/plans/G2d_large_loss_characteristics.md`.

The original policy CL defers the route touching more overfull cells and breaks ties by route size. KCL first protects the longer remaining dependency chain. CKL considers that chain only after congestion ties. In the P3 conflict pattern, the center A conflicts with both leaves B and C, while B and C can run together. G2 compares two completions after changing one event on a reference schedule. Positive Y = T_A − T_BC favors the leaves. Positive policy Δ denotes improvement over always choosing BC at that event.

Please address four questions.

1. Which conclusions about criticality, congestion and supply are supported by the original paired comparisons? Where did subsequent experiments narrow the population or change the outcome being estimated?
2. Distinguish the criterion and priority comparisons in D, the repeated intervention in F and the single intervention in G. Identify a plausible alternative explanation for the observed gaps and a concrete test.
3. Check denominators, paired comparisons, reuse of F NEW, and the distinction between improvement over MSNR and improvement over fixed BC. Separate values you can verify in files from values available only as reported summaries.
4. Review the proposed G2d tail definition, controls, rare events, score ranking and pilot gates. Recommend one next experiment with the greatest value for the original question.

Give a short verdict followed by a table ordered by consequence. For each issue, name the evidence file and row or section, state which conclusion is affected and propose the smallest useful correction. End with a decision on G2d pilot readiness. Identify any unavailable raw files and leave unmeasured outcomes explicitly open.
