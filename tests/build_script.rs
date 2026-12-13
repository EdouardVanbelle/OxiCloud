//! Runs `build.rs`'s pure helpers as real tests.
//!
//! A build script is not a test target, so the `#[cfg(test)] mod tests`
//! inside `build.rs` is never collected — `cargo test` reports `0 tests` for
//! every non-lib target. Its two `strip_describe_suffix` cases had therefore
//! never executed. Including the file here as a module puts them, and the
//! regression pin below, in a target the harness actually runs.
//!
//! `#[path]` rather than a shared crate: these are three small pure helpers,
//! and a `build-support` crate would have to be a workspace member that the
//! build script depends on — more machinery than the problem deserves.
//!
//! `build.rs`'s `main` and its git-invoking helpers come along unused, hence
//! the `dead_code` allowance. Nothing here executes `main`, so no git
//! commands run and no `cargo:` directives are emitted.

#[allow(dead_code)]
#[path = "../build.rs"]
mod build_script;

use build_script::{first_env, strip_describe_suffix};

/// Every published image was stamped `branch=unknown`, and this is why.
///
/// `first_env` searched for the first key that EXISTED and only then
/// filtered out empty values — so it committed to an empty match and never
/// looked at the remaining keys:
///
/// ```ignore
/// keys.iter().find_map(|k| env::var(k).ok()).filter(|s| !s.is_empty())
/// ```
///
/// The Dockerfile threads all three GitHub variables into the build, and on
/// a PUSH `GITHUB_HEAD_REF` is set but EMPTY — it only carries a value for
/// pull requests. Being first in the branch list, it won, was discarded as
/// empty, and the chain fell through to `git rev-parse`, which finds no
/// `.git` inside the container. Result: `branch=unknown` on every image,
/// while `GIT_HASH` was fine purely because `GITHUB_SHA` happens to be
/// first in its own list and is never empty.
///
/// Fixed by moving the emptiness check inside the search
/// (`filter_map(...).find(...)`).
#[test]
fn first_env_skips_keys_that_are_set_but_empty() {
    // Names unique to this test: `cargo test` runs tests in threads that
    // share one environment, so a generic name could collide with another
    // test mutating the same variable.
    const EMPTY: &str = "ENOIKO_TEST_FIRST_ENV_EMPTY";
    const SET: &str = "ENOIKO_TEST_FIRST_ENV_SET";

    // SAFETY: both names are unique to this test, so no other thread reads
    // or writes them.
    unsafe {
        std::env::set_var(EMPTY, "");
        std::env::set_var(SET, "main");
    }

    assert_eq!(
        first_env(&[EMPTY, SET]).as_deref(),
        Some("main"),
        "an earlier key that is set-but-empty must not shadow a later one \
         that has a value — this is the `branch=unknown` regression"
    );

    // And the ordinary case still short-circuits on the first real value.
    assert_eq!(first_env(&[SET, EMPTY]).as_deref(), Some("main"));

    // All empty or absent still yields None, so callers keep their fallback.
    assert_eq!(first_env(&[EMPTY]), None);
    assert_eq!(first_env(&["ENOIKO_TEST_FIRST_ENV_ABSENT"]), None);
}

/// One assertion on `strip_describe_suffix` so the import is load-bearing:
/// if someone deletes it, this file stops compiling rather than silently
/// dropping coverage.
///
/// Its thorough cases are NOT duplicated here. `build.rs`'s own
/// `#[cfg(test)] mod tests` comes along with the `#[path]` include above, so
/// those four tests now execute for the first time — the point of this file
/// is to run them, not to copy them.
#[test]
fn strip_describe_suffix_is_reachable() {
    assert_eq!(strip_describe_suffix("0.9.2-3-g4f12bd25-dirty"), "0.9.2");
}
