"""Audit the recorded finite-factory trajectory without rescheduling any operation.

A step row reuses diagnostic occurrence IDs. Its aligned executed and ports lists
link directly to the matching raw schedule entries for the complete route trees.
"""
from collections import Counter, defaultdict
from verify_replay import check


def bounds(n, d, m=3):
    """Inclusive model interval for a nonempty, fully charged, progressing run."""
    check(all(type(x) is int and x > 0 for x in (n, d, m)), "Invalid supply parameters")
    q, r = divmod(n-1, m)
    return q, r, 1+d*q, 1+max(m, d)*q+r


def _pattern(d, times, drops):
    """Match the absolute j*d pattern at complete triples, preserving simultaneous uses."""
    fields = dict(first_block=None, first_block_step=None, remaining_after_block=None,
                  later_full_blocks=None, matching_later_blocks=None, pattern_persists=None,
                  drops_after_block=None, block_status=None)
    if d not in (3, 5):
        return fields
    matches = [times[3*j:3*j+3] == [j*d, j*d+1, j*d+2] for j in range(len(times)//3)]
    fields["block_status"] = "not_observed"
    if any(matches):
        j = matches.index(True)
        later = matches[j+1:]
        fields.update(first_block=j, first_block_step=j*d, remaining_after_block=len(times)-3*(j+1),
                      later_full_blocks=len(later), matching_later_blocks=sum(later),
                      pattern_persists=all(later) if later else None,
                      drops_after_block=sum(k for t,k in drops.items() if t>j*d+2),
                      block_status="last_full" if not later else "persists" if all(later) else "broken")
    return fields


def metrics(raw, emit=None):
    """Return scalar run fields and optionally stream one record per elapsed step.

    Structural inconsistencies are trace errors. An observed zero-progress step
    with an available terminal is counted instead and suppresses bound application.
    """
    n = len(raw["operations"])
    length = raw["makespan"]
    check(raw["status"]=="complete" and raw["completed"] and n>0 and
          n==raw["num_nodes_total"]==raw["num_nodes_completed"]==len(raw["schedule"])
          and length==len(raw["admission"])==raw["total_elapsed_steps"] and length>0,
          "Incomplete or empty diagnostic")
    factory = raw["factory"]
    d = raw["identity"]["supply"]["cooldown"]
    finite = d is not None
    layout = raw["identity"]["layout_details"]
    ports = layout["magic_terminals"]
    check(len(ports)==len(set(ports))==3, "Expected three distinct terminals")
    if finite:
        check(d in (1,2,3,5) and factory and not factory["unlimited"] and
              factory["preparation_cycles"]==d and factory["num_terminals"]==3 and
              layout["initial_supply"]=={"cooldown":d,"ready_terminals":ports},
              "Finite factory configuration")
    else:
        check(factory is None and layout["initial_supply"] is None, "Unexpected unlimited stock")
    # Maintain the frontier from the frozen operation predecessors. Only operations
    # completed by a prior step are eligible. Ties follow the diagnostic ID order.
    successors = [[] for _ in range(n)]
    need = []
    for i,op in enumerate(raw["operations"]):
        parents = op["predecessors"]
        check(op["id"]==i and op["needs_magic"] and all(0<=p<i for p in parents)
              and len(set(parents))==len(parents), "Expected ordered one-state operations")
        need.append(len(parents))
        for p in parents:
            successors[p].append(i)
    frontier = {i for i,c in enumerate(need) if c==0}
    schedule = defaultdict(list)
    for row in raw["schedule"]:
        schedule[row["step"]].append(row)
    check(min(schedule)>=0 and max(schedule)==length-1, "Schedule time range")
    packing = {p["step"]:p for p in raw["packing"]}
    check(len(packing)==len(raw["packing"]) and all(0<=t<length for t in packing), "Packing step range")
    decisions = defaultdict(list)
    for v in raw["decisions"]:
        check(v["step"] in packing, "Decision outside packing")
        decisions[v["step"]].append(v["chosen"])
    next_ready = dict.fromkeys(ports,0)
    repeats = Counter()
    times = []
    drops = {}
    ready_sum = admitted_sum = admitted_steps = partial = available_sum = waits = 0
    drop_steps = reroutes = no_ready = failures = violations = consumed = 0
    first_violation = None
    for t,adm in enumerate(raw["admission"]):
        remaining = n-len(times)
        ready, admitted = adm["ready"], adm["admitted"]
        available = [p for p in ports if next_ready[p]<=t] if finite else None
        check(remaining>0 and adm["step"]==t and ready==sorted(frontier), f"Step {t}: ready set/order")
        check(adm["ready_terminals"]==available, f"Step {t}: cooldown or port order")
        check(admitted==(ready[:len(available)] if finite else ready), f"Step {t}: admission")
        ready_sum += len(ready)
        admitted_sum += len(admitted)
        admitted_steps += bool(admitted)
        is_partial = 0<len(admitted)<len(ready)
        partial += is_partial
        no_ready += not ready
        check(bool(admitted)==(t in packing), f"Step {t}: packing coverage")
        batch = packing.get(t,{})
        routes = batch.get("routes",[])
        successful = [r for r in routes if r["success"]]
        attempted = [r["operation"] for r in routes]
        check(len(set(attempted))==len(attempted) and set(attempted)<=set(admitted),
              f"Step {t}: routing targets")
        done = schedule.get(t,[])
        executed = [e["operation"] for e in done]
        used = [e["terminals"][0] for e in done]
        check(executed==[r["operation"] for r in successful] and
              all(r["terminals"]==e["terminals"] for r,e in zip(successful,done)) and
              all(p in next_ready for p in used), f"Step {t}: successful routes vs commits")
        chosen = decisions.get(t,[])
        stats = batch.get("stats",{})
        check(len(chosen)==len(set(chosen))==stats.get("dropped",0) and
              set(chosen)<=set(attempted)-set(executed), f"Step {t}: drop mismatch")
        drops[t] = len(chosen)
        drop_steps += bool(chosen)
        repeats.update(chosen)
        reroutes += stats.get("reroutes",0)
        failed_count = len(admitted)-len(executed)-len(chosen)
        failures += failed_count>0
        is_wait = bad = None
        if finite:
            available_sum += len(available)
            # Reserved ports can appear on failed routes. Only successful commits debit stock.
            reserved = [r["terminals"][0] for r in routes]
            check(len(set(reserved))==len(reserved) and set(reserved)<=set(available),
                  f"Step {t}: duplicate or unavailable reservation")
            check(len(executed)==len(set(used)) and set(used)<=set(available),
                  f"Step {t}: duplicate or unavailable consumption")
            for p in used:
                next_ready[p]=t+d
            consumed += len(used)
            is_wait = bool(ready) and not available and not executed
            bad = bool(available) and not executed
            waits += is_wait
            violations += bad
            if bad and first_violation is None:
                first_violation=t
        if emit is not None:
            emit(dict(step=t, remaining=remaining, ready=ready, admitted=admitted, executed=executed,
                      ready_count=len(ready), admitted_count=len(admitted), executed_count=len(executed),
                      excluded=len(ready)-len(admitted), partial_admission=is_partial,
                      available_ports=available, available_count=len(available) if finite else None,
                      ports=used, consumed_ports=used if finite else None, consumed=len(used) if finite else None,
                      wait=is_wait, progress_violation=bad, dropped=chosen, drop_count=len(chosen),
                      reroutes=stats.get("reroutes",0), routing_failures=failed_count))
        for op in executed:
            frontier.remove(op)
            for child in successors[op]:
                need[child]-=1
                if need[child]==0:
                    frontier.add(child)
        times.extend([t]*len(executed))
    check(not frontier and len(times)==n, "Incomplete execution coverage")
    deferred = sum(repeats.values())
    repeat_defers = deferred-len(repeats)
    check(deferred==raw["defers"] and drop_steps==raw["drop_steps"] and reroutes==raw["reroutes"]
          and repeat_defers==raw["deferred_repeats"] and ready_sum-admitted_sum==raw["supply_admission_blocks"]
          and length-admitted_steps==raw["scheduler_idle_admissions"], "Diagnostic counters")
    q=r=lower=upper=slack=applicable=None
    if finite:
        check(consumed==n==factory["total_consumed"] and waits==factory["total_wait_cycles"] and
              length==factory["current_time"] and
              sum(x<=length-1 for x in next_ready.values())==factory["num_ready"],"Factory counters")
        q,r,lower,upper=bounds(n,d)
        applicable = violations==0
        slack=length-lower
        check(slack>=0, "Supply lower bound")
        if applicable:
            check(length<=upper, "Progressing run exceeds upper bound")
    return dict(ready_sum=ready_sum, admitted_sum=admitted_sum, excluded_sum=ready_sum-admitted_sum,
                admitted_steps=admitted_steps, partial_admission_steps=partial, committed_sum=len(times),
                available_sum=available_sum if finite else None, consumed=consumed if finite else None,
                wait_steps=waits if finite else None, progress_violations=violations if finite else None,
                first_progress_violation=first_violation,no_ready_steps=no_ready,routing_failure_steps=failures,
                drop_steps=drop_steps, drop_step_pct=100*drop_steps/length,
                drop_admitted_pct=100*drop_steps/admitted_steps if admitted_steps else None,
                defers=deferred,repeat_defers=repeat_defers,reroutes=reroutes,
                q=q,r=r,lower=lower,upper=upper,slack=slack,bound_applicable=applicable,
                **_pattern(d,times,drops))
