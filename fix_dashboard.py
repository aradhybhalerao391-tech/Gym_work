#!/usr/bin/env python
with open('apps/member/src/app/page.tsx', 'r') as f:
    content = f.read()

# Fix 1: Replace the load() function with proper timeout/error handling
old_load = """const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [dash, planList] = await Promise.all([
        apiFetch<DashboardData>("/me/dashboard", { audience: "MEMBER" }),
        apiFetch<PlanSummary[]>("/public/plans", { audience: "MEMBER" }),
      ]);
      setData(dash);
      setPlans(planList);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load your dashboard.", requestId: "-" }),
      );
    } finally {
      setLoading(false);
    }
  }, []);"""

new_load = """const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    // 5-second timeout for dashboard fetch
    const timeout = setTimeout(() => {
      setError(new ApiError({ status: 504, code: "LOAD_TIMEOUT", message: "Dashboard request timed out. Please try again." }));
      setLoading(false);
    }, 5000);
    try {
      const [dash, planList] = await Promise.all([
        apiFetch<DashboardData>("/me/dashboard", { audience: "MEMBER" }),
        apiFetch<PlanSummary[]>("/public/plans", { audience: "MEMBER" }),
      ]);
      clearTimeout(timeout);
      setData(dash);
      setPlans(planList);
    } catch (err) {
      clearTimeout(timeout);
      setError(
        err instanceof ApiError
          ? err
          : new ApiError({ status: 0, code: "LOAD_FAILED", message: "Could not load your dashboard." }),
      );
    }
  }, []);"""

if old_load in content:
    content = content.replace(old_load, new_load)
    print('Fixed load() function')
else:
    print('old_load pattern not found')
    # Show actual const load content
    idx = content.index('const load')
    print('Actual load function:')
    print(content[idx:idx+300])

# Fix 2: Fix the second useEffect to also set loading: false on error
old_eff2 = """React.useEffect(() => {
    let active = true;
    (async () => {
      const [payRes, sessionRes, progressRes] = await Promise.allSettled([
        apiFetch\$\\<\\>PaymentRecord[]>("/me/payments?limit=4", { audience: "MEMBER" }),
        apiFetch\$\\<\\>WorkoutSessionItem[]>("/me/workouts/sessions", { audience: "MEMBER" }),
        apiFetch<ProgressPayload>("/me/progress", { audience: "MEMBER" }),
      ]);
      if (!active) return;
      setExtras({
        loading: false,
        payments: payRes.status === "fulfilled" ? payRes.value.data.slice(0, 4) : null,
        sessions: sessionRes.status === "fulfilled" ? sessionRes.value.data : null,
        progress: progressRes.status === "fulfilled" ? progressRes.value : null,
      });
    })();
    return () => {
      active = false;
    };
  }, []);"""

new_eff2 = """React.useEffect(() => {
    let active = true;
    (async () => {
      const [payRes, sessionRes, progressRes] = await Promise.allSettled([
        apiFetch\$\\<\\>PaymentRecord[]>("/me/payments?limit=4", { audience: "MEMBER" }),
        apiFetch\$\\<\\>WorkoutSessionItem[]>("/me/workouts/sessions", { audience: "MEMBER" }),
        apiFetch<ProgressPayload>("/me/progress", { audience: "MEMBER" }),
      ]);
      if (!active) return;
      const allSettled = payRes.status === "fulfilled" && sessionRes.status === "fulfilled" && progressRes.status === "fulfilled";
      setExtras({
        loading: allSettled,
        payments: payRes.status === "fulfilled" ? payRes.value.data.slice(0, 4) : null,
        sessions: sessionRes.status === "fulfilled" ? sessionRes.value.data : null,
        progress: progressRes.status === "fulfilled" ? progressRes.value : null,
      });
    })();
    return () => {
      active = false;
    };
  }, []);"""

if old_eff2 in content:
    content = content.replace(old_eff2, new_eff2)
    print('Fixed second useEffect')
else:
    print('old_eff2 pattern not found')

with open('apps/member/src/app/page.tsx', 'w') as f:
    f.write(content)

print('Fix complete')