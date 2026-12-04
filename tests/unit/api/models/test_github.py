# Copyright (c) 2020-2026 CRS4
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from unittest.mock import MagicMock

import github
import pytest
from github.WorkflowRun import WorkflowRun

import lifemonitor.api.models as models
from lifemonitor.api.models.repositories.github import GithubWorkflowRepository
from lifemonitor.api.models.services.github.utils import get_workflow_params
from lifemonitor.api.models.workflows import Workflow
from tests.conftest_helpers import get_github_token
from tests.utils import SerializableMock

logger = logging.getLogger(__name__)

build_query_limit = 20

# reference to the main workflow installed on lifemonitor/workflow-tests repository
# workflow_tests_resource = '/repos/lifemonitor/workflow-tests/actions/workflows/28339110'
workflow_tests_resource = '/repos/kikkomep/workflow-tests/actions/workflows/182903117'
workflow_tests_resource_name = '/repos/kikkomep/workflow-tests/actions/workflows/main.yml'

# set token from env
token = get_github_token()
LIVE_GITHUB_TESTS = os.environ.get("LM_LIVE_GITHUB_TESTS", "").strip().lower() in ("1", "true", "yes")
requires_live_token = pytest.mark.skipif(
    LIVE_GITHUB_TESTS and not token,
    reason="Github token not set for live GitHub tests",
)


def _make_mock_workflow_run(run_id: int, run_number: int, branch: str,
                            created_at: datetime, conclusion: str = "success",
                            tag: Optional[str] = None) -> SerializableMock:
    run = SerializableMock()
    run.id = run_id
    run.run_number = run_number
    run.head_branch = tag or branch
    run.head_sha = f"sha-{tag or branch}-{run_id}"
    run.status = "completed"
    run.conclusion = conclusion
    run.created_at = created_at
    run.updated_at = created_at + timedelta(seconds=60)
    run.run_started_at = created_at
    run.html_url = f"https://github.com/kikkomep/workflow-tests/actions/runs/{run_id}"
    run.raw_data = {
        "id": run_id,
        "run_number": run_number,
        "head_branch": tag or branch,
        "head_sha": run.head_sha,
        "status": "completed",
        "conclusion": conclusion,
        "run_attempt": 1,
        "created_at": created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "html_url": run.html_url,
    }
    return run


def _build_mock_runs() -> List[SerializableMock]:
    base_time = datetime(2026, 11, 1, 12, 0, 0)
    specs = [
        ("0.1.0", "0.1.0", "success"),
        ("0.1.0", "0.1.0", "failure"),
        ("0.2.0", "0.2.0", "success"),
        ("0.2.0", "0.2.0", "success"),
        ("0.3.0", "0.3.0", "success"),
        ("0.3.0", "0.3.0", "failure"),
        ("develop", None, "success"),
        ("develop", None, "success"),
        ("main", None, "success"),
        ("main", None, "failure"),
    ]
    runs = []
    for idx, (branch, tag, conclusion) in enumerate(specs):
        run_id = 10000 + (len(specs) - idx)
        day_offset = 4 if idx == 5 else idx
        created_at = base_time - timedelta(days=day_offset)
        runs.append(_make_mock_workflow_run(
            run_id=run_id,
            run_number=len(specs) - idx,
            branch=branch,
            tag=tag,
            created_at=created_at,
            conclusion=conclusion,
        ))
    return runs

# Fixtures are matched to test arguments through their name, so the warning
# about redefining the outer name gets in our way.
# pylint: disable=redefined-outer-name


@pytest.fixture
def api_url() -> str:
    return 'https://api.github.com'


@pytest.fixture
def repo_full_name() -> str:
    return "kikkomep/workflow-tests"


@pytest.fixture
def test_workflow_resource() -> str:
    return workflow_tests_resource


@pytest.fixture
def test_workflow_resource_name() -> str:
    return workflow_tests_resource_name


@pytest.fixture
def test_workflow_resource_external_link(repo_full_name) -> str:
    return f"https://github.com/{repo_full_name}/actions/workflows/main.yml"


@pytest.fixture
def git_ref(request):
    ref_type = "branch"
    ref_value = "main"
    ref = None
    try:
        ref_type = request.param[0]
        ref_value = request.param[1]
    except Exception:
        logger.debug("Not param for test_instance fixture")
    # set repo ref
    if ref_type and ref_value:
        ref = f"refs/{'heads' if ref_type == 'branch' else 'tags'}/{ref_value}"
    return ref_type, ref_value, ref


@requires_live_token
@pytest.fixture
def test_instance(request, git_ref, repo_full_name,
                  test_workflow_resource, test_workflow_resource_external_link,
                  mocker):
    ref_type, ref_value, ref = git_ref
    test_resource = test_workflow_resource
    try:
        test_resource = request.param
    except Exception:
        pass
    # define a parametric revision
    revision = SerializableMock()
    revision.main_ref = SerializableMock()
    revision.main_ref.shorthand = ref_value
    revision.sha = f"sha-{ref_value}" if ref_value else "sha-main"
    revision.created = datetime(2026, 10, 1, 12, 0, 0)
    revision.is_branch = lambda: ref_type == "branch"
    revision.is_tag = lambda: ref_type == "tag"
    # define a test suite mock
    test_suite = SerializableMock()
    test_suite.workflow_version = SerializableMock()
    test_suite.workflow_version.version = revision.main_ref.shorthand
    test_suite.workflow_version.revision = revision if ref_value else None
    test_suite.workflow_version.created = None
    test_suite.workflow_version.previous_version = None
    test_suite.workflow_version.next_version = None
    if LIVE_GITHUB_TESTS:
        test_suite.workflow_version.repository = GithubWorkflowRepository(repo_full_name, ref=ref)
    else:
        class _MockGithubWorkflowRepo:
            def __init__(self, full_name, ref, rev):
                self.full_name = full_name
                self.ref = ref
                self._rev = rev

            def get_revision(self):
                return self._rev

            @property
            def revision(self):
                return self.get_revision()

        test_suite.workflow_version.repository = _MockGithubWorkflowRepo(
            repo_full_name, ref, revision if ref_value else None
        )
    # define a test_instance mock
    instance = SerializableMock()
    instance.resource = test_resource
    instance.test_suite = test_suite
    # Mock the external_link property
    instance.external_link = test_workflow_resource_external_link
    return instance


@pytest.fixture
def test_instance_one_version(test_instance):
    test_instance.test_suite.workflow_version.previous_version = None
    test_instance.test_suite.workflow_version.next_version = None
    return test_instance


@pytest.fixture
def github_token() -> Optional[models.TestingServiceToken]:
    if token:
        return models.TestingServiceToken('Bearer', token)
    if not LIVE_GITHUB_TESTS:
        return models.TestingServiceToken('Bearer', 'mock-github-token')
    return None


@pytest.fixture
def github_service(redis_cache, api_url: str,
                   github_token: models.TestingServiceToken,
                   mocker) -> models.GithubTestingService:
    service = models.GithubTestingService(url=api_url, token=github_token)
    if LIVE_GITHUB_TESTS:
        return service

    mock_runs = _build_mock_runs()

    def _filter_runs(i, branch=None, tag=None, created=None, limit=None, **kwargs):
        if branch is None and tag is None and created is None:
            branch, tag, created = get_workflow_params(i)
            if branch is not github.GithubObject.NotSet or tag is not github.GithubObject.NotSet:
                created = github.GithubObject.NotSet

        filtered = list(mock_runs)
        if branch and branch is not github.GithubObject.NotSet:
            filtered = [r for r in filtered if r.head_branch == branch]
        elif tag and tag is not github.GithubObject.NotSet:
            filtered = [r for r in filtered if r.head_branch == tag]

        if isinstance(created, str) and created is not github.GithubObject.NotSet:
            def _to_naive(dt_str: str) -> datetime:
                dt = datetime.fromisoformat(dt_str)
                return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt

            if ".." in created:
                start_s, end_s = created.split("..", 1)
                start_dt, end_dt = _to_naive(start_s), _to_naive(end_s)
                filtered = [r for r in filtered if start_dt <= r.created_at <= end_dt]
            elif created.startswith(">="):
                start_dt = _to_naive(created[2:])
                filtered = [r for r in filtered if r.created_at >= start_dt]
            elif created.startswith("<="):
                end_dt = _to_naive(created[2:])
                filtered = [r for r in filtered if r.created_at <= end_dt]
            elif created.startswith(">"):
                start_dt = _to_naive(created[1:])
                filtered = [r for r in filtered if r.created_at > start_dt]
            elif created.startswith("<"):
                end_dt = _to_naive(created[1:])
                filtered = [r for r in filtered if r.created_at < end_dt]

        if limit is not None:
            filtered = filtered[:limit]
        return filtered

    mocker.patch.object(service, "check_connection", return_value=True)
    mocker.patch.object(
        service._gh_rest_service,
        "fetch_workflow_runs_by_test_instance",
        side_effect=_filter_runs,
    )
    mocker.patch.object(
        service,
        "get_test_builds",
        side_effect=lambda inst, limit=10: [
            models.GithubTestBuild(service, inst, r)
            for r in _filter_runs(inst, limit=limit)
        ],
    )
    mocker.patch.object(
        service,
        "get_test_build",
        side_effect=lambda inst, build_id: next(
            (models.GithubTestBuild(service, inst, r) for r in mock_runs if r.id == build_id),
            None,
        ),
    )
    mock_repo = MagicMock()
    mock_repo.get_workflows.return_value = [MagicMock(id=182903117, name="Tests")]
    mocker.patch.object(service._gh_rest_service._gh_service, "get_repo", return_value=mock_repo)
    return service


@pytest.fixture
def versioned_workflow_versions() -> List[str]:
    """
    Returns a list of workflow versions for testing purposes.
    """
    return ["main", "develop", "0.1.0", "0.2.0", "0.3.0"]


@pytest.mark.skipif(not token, reason="Github token not set")
@pytest.fixture
def versioned_github_workflow(request, user1,
                              git_ref, repo_full_name,
                              test_workflow_resource, test_workflow_resource_name,
                              versioned_workflow_versions: list[str]) -> Workflow:
    logger.debug("Test request: %r", request)
    ref_type, ref_value, ref = git_ref
    logger.debug("Git ref: %r", git_ref)
    logger.debug("Repo full name: %s", repo_full_name)
    logger.debug("Test workflow resource: %s", test_workflow_resource)
    logger.debug("Workflow resource name: %s", test_workflow_resource_name)
    # check if the test workflow resource is the same as the repo full name
    if test_workflow_resource == f'/repos/{repo_full_name}/actions/workflows/28339110':
        logger.debug("Test workflow resource matches the repo full name")
    from tests.utils import register_workflow

    versions = list(versioned_workflow_versions)
    # versions = ["0.1.0"]

    # set workflow data
    wf_data = {
        "name": "Github Versioned Test Workflow",
        # "version": v,
        "uuid": "12345678-1234-5678-1234-567812345678",
        # "roc_link": f"file:///lm/tests/crates/workflow-tests/lifemonitor-workflow-tests-{v}.zip",
    }

    from lifemonitor.db import db
    with db.session().no_autoflush:
        # register the workflow
        logger.debug("Registering workflow with data: %r", wf_data)

        # Refer to the workflow as a Workflow object
        w: Workflow = None

        # register versions
        for i, v in enumerate(versions):
            wf_data['version'] = v
            wf_data['roc_link'] = f"file:///lm/tests/crates/versioned-workflow-tests/workflow-tests-{v}.zip"
            logger.debug("Adding version %s to workflow %s", v, w)
            wf_data, wf_version = register_workflow(
                user1, wf_data,
            )
            w: Workflow = wf_version.workflow
    return w


@requires_live_token
def test_registration_versioned_github_workflow(request, user1,
                                                git_ref, repo_full_name,
                                                test_workflow_resource, test_workflow_resource_name,
                                                versioned_workflow_versions: list[str]) -> Workflow:
    logger.debug("Test request: %r", request)
    ref_type, ref_value, ref = git_ref
    logger.debug("Git ref: %r", git_ref)
    logger.debug("Repo full name: %s", repo_full_name)
    logger.debug("Test workflow resource: %s", test_workflow_resource)
    logger.debug("Workflow resource name: %s", test_workflow_resource_name)
    # check if the test workflow resource is the same as the repo full name
    if test_workflow_resource == f'/repos/{repo_full_name}/actions/workflows/28339110':
        logger.debug("Test workflow resource matches the repo full name")
    from tests.utils import register_workflow

    versions = list(versioned_workflow_versions)

    # set workflow data
    first_version = versions.pop(0)
    wf_data = {
        "name": "Github Versioned Test Workflow",
        "version": first_version,
        "uuid": "12345678-1234-5678-1234-567812345670",
        "roc_link": (
            "https://github.com/kikkomep/workflow-tests"
            if LIVE_GITHUB_TESTS
            else f"file:///lm/tests/crates/versioned-workflow-tests/workflow-tests-{first_version}.zip"
        ),
    }

    from lifemonitor.db import db
    from lifemonitor.exceptions import NotValidROCrateException
    with db.session().no_autoflush:
        # register the workflow
        logger.debug("Registering workflow with data: %r", wf_data)

        try:
            wf_data, wf = register_workflow(
                user1, wf_data,
            )
        except NotValidROCrateException as e:
            if LIVE_GITHUB_TESTS and "429" in str(e):
                pytest.skip(f"GitHub throttled RO-Crate archive download: {e}")
            raise
        logger.debug("Workflow registered: %r", wf)
        assert wf.uuid, "Workflow UUID not set"

        w: Workflow = wf.workflow
        # register versions
        for i, v in enumerate(versions):
            wf_data['version'] = v
            if not LIVE_GITHUB_TESTS:
                wf_data['roc_link'] = f"file:///lm/tests/crates/versioned-workflow-tests/workflow-tests-{v}.zip"
            logger.debug("Adding version %s to workflow %s", v, w)
            wf_data, wf_version = register_workflow(
                user1, wf_data,
            )
    return w


@pytest.mark.skipif(not token, reason="Github token not set")
def test_connection_no_api_url(github_token):
    # Test that the GithubTestingService works without specifying a URL for the API.
    # The API URL isn't implemented as a fixture parameter to `github_service` because
    # that would result in repeating all the tests with both fixture values, which
    # makes it more likely that the tests will fail due to GitHub's API request limit rate.
    github_service = models.GithubTestingService(token=github_token)
    assert github_service.check_connection()


@requires_live_token
def test_connection(github_service):
    assert github_service.check_connection()


def test_workflow_configuration(versioned_github_workflow: Workflow, versioned_workflow_versions: List[str]):
    assert list(versioned_github_workflow.versions.keys()) == list(reversed(versioned_workflow_versions)), \
        "Workflow versions do not match expected values"


def test_github_params(versioned_github_workflow: Workflow,
                       versioned_workflow_versions: List[str],
                       github_service: models.GithubTestingService):
    logger.debug("Test workflow: %r", versioned_github_workflow)
    assert versioned_github_workflow.name == "Github Versioned Test Workflow"

    versioned_workflow_versions = ["0.1.0"]
    # Check that the workflow has the expected number of versions
    for version in versioned_workflow_versions:
        logger.info("Testing version: %s", version)
        test_instance = versioned_github_workflow.versions[version].test_suites[0].test_instances[0]
        branch, tag, created = get_workflow_params(test_instance)
        logger.warning("Branch: %s, Tag: %s, Created: %s", branch, tag, created)
        assert branch == version or tag == version, f"Version {version} should map to a branch or tag"
        assert created, f"Created date for version {version} is not set"
        if version == "main":
            assert branch == "main", "Main version should map to the main branch"
        elif version == "develop":
            assert branch == "develop", "Develop version should map to the develop branch"
        elif version.startswith("0."):
            assert tag == version, f"Version {version} should map to a tag"


@requires_live_token
@pytest.mark.parametrize("git_ref", [("tag", "0.1.0")], indirect=True)
def test_get_builds(github_service, git_ref, test_instance_one_version):
    builds = github_service.get_test_builds(test_instance_one_version)
    assert len(builds) == 2
    assert all(isinstance(b, models.GithubTestBuild) for b in builds)
    # verify order by decreasing timestamp
    for i in range(len(builds) - 1):
        assert builds[i].timestamp >= builds[i + 1].timestamp


@requires_live_token
@pytest.mark.parametrize("git_ref", [(None, None)], indirect=True)
def test_get_builds_limit(github_service, git_ref, test_instance_one_version):
    for number_of_builds in range(1, 5):
        builds = github_service.get_test_builds(test_instance_one_version, limit=number_of_builds)
        assert len(builds) == number_of_builds, "Returned number of builds != specified limit"


@requires_live_token
@pytest.mark.parametrize("git_ref", [(None, None)], indirect=True)
def test_get_one_build(github_service, git_ref, test_instance_one_version):
    builds = github_service.get_test_builds(test_instance_one_version, limit=10)
    test_build = builds[3]
    logger.debug("Loaded builds: {}".format(builds))
    logger.debug("Selected build: {}".format(test_build))
    build = github_service.get_test_build(test_instance_one_version, test_build.id)
    logger.debug("Found build: {}".format(build))
    assert build
    assert build.id == test_build.id
    for p in ('id', 'build_number', 'duration', 'metadata', 'revision', 'result', 'status', 'timestamp', 'url'):
        assert getattr(build, p), "Unable to find the property {}".format(p)


@requires_live_token
@pytest.mark.parametrize("git_ref", [(None, None)], indirect=True)
def test_get_last_builds(github_service: models.GithubTestingService, git_ref, test_instance_one_version):
    the_builds = github_service.get_test_builds(test_instance_one_version, limit=build_query_limit)
    # latest build
    last_build = github_service.get_last_test_build(test_instance_one_version)
    assert last_build.id == the_builds[0].id
    # latest passed build
    latest_passed_build = github_service.get_last_passed_test_build(test_instance_one_version)
    # Get first passed build from the list, or None if there are None
    build = next((b for b in the_builds if b.is_successful()), None)
    assert build == latest_passed_build or (build is None) or \
        (build is not None and latest_passed_build is not None and build.id == latest_passed_build.id)
    # latest failed build
    latest_failed_build = github_service.get_last_failed_test_build(test_instance_one_version)
    build = next((b for b in the_builds if not b.is_successful()), None)
    assert build == latest_failed_build or build is None or \
        (build is not None and latest_failed_build is not None and build.id == latest_failed_build.id)


# @pytest.mark.skipif(not token, reason="Github token not set")
# @pytest.mark.parametrize("git_ref", [("branch", "main")], indirect=True)
# @pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
# def test_instance_builds_filtered_by_branch(github_service: models.GithubTestingService, git_ref, test_instance):
#     # retrieve repo and ref info
#     ref_type, ref_value, ref = git_ref
#     _, repository, workflow_id = github_service._get_workflow_info(test_instance.resource)
#     # get github workflow
#     gh_workflow = github_service._get_gh_workflow(repository, workflow_id)
#     logger.debug("Gh Workflow: %r", gh_workflow)
#     # get runs filtered by branch
#     runs: List[WorkflowRun] = list(run for run in itertools.islice(
#         github_service.__get_gh_workflow_runs__(gh_workflow, branch=ref_value), build_query_limit))
#     logger.debug("Runs: %r", runs)
#     # check if runs refer to the expected branch
#     for run in runs:
#         assert run.head_branch == ref_value, f"Unexpected branch for workflow run {run}"

@requires_live_token
@pytest.mark.parametrize("git_ref", [("branch", "main")], indirect=True)
@pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
def test_instance_builds_filtered_by_branch(github_service: models.GithubTestingService, git_ref, test_instance):
    # extract git_ref details
    ref_type, ref_value, ref = git_ref
    logger.debug("Test instance %r git_ref: %s %s %s", test_instance, ref_type, ref_value, ref)
    # get runs filtered by branch
    runs: List[WorkflowRun] = github_service._gh_rest_service\
        .fetch_workflow_runs_by_test_instance(test_instance, branch=ref_value)
    logger.debug("Runs: %r", runs)
    # check if runs refer to the expected branch
    for run in runs:
        assert run.head_branch == ref_value, f"Unexpected branch for workflow run {run}"


# @pytest.mark.skipif(not token, reason="Github token not set")
# @pytest.mark.parametrize("git_ref", [(None, None)], indirect=True)
# @pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
# def test_get_runs_by_date(github_service: models.GithubTestingService, git_ref, test_instance):
#     # retrieve repo and ref info
#     ref_type, ref_value, ref = git_ref
#     _, repository, workflow_id = github_service._get_workflow_info(test_instance.resource)
#     # get github workflow
#     gh_workflow = github_service._get_gh_workflow(repository, workflow_id)
#     logger.debug("Gh Workflow: %r", gh_workflow)
#     # get runs filtered by branch
#     runs = list(run for run in itertools.islice(
#         github_service.__get_gh_workflow_runs__(gh_workflow, branch=ref_value), build_query_limit))
#     logger.debug("Runs: %r", runs)

#     # get the latest n runs
#     n = round(len(runs) / 2)
#     nrun = runs[n]
#     logger.debug("N=%d run: %r --> %r", n, nrun, nrun.created_at)
#     for run in runs:
#         logger.debug("Run: %r --> %r -- %r", run, run.created_at, run.created_at > nrun.created_at)
#     logger.debug("Number of runs: %d", len(runs))

#     # get all runs after nrun
#     runs_after = [_ for _ in github_service.__get_gh_workflow_runs__(
#         gh_workflow, branch=ref_value,
#         created="{}..{}".format(nrun.created_at.isoformat(),
#                                 runs[0].created_at.isoformat()))]
#     logger.debug("Runs after: %r --- num: %r", runs_after, len(runs_after))
#     # check number of runs
#     assert len(runs_after) == (len(runs) - n), "Unexpected number of runs"
#     # check run creation time
#     for run in runs_after:
#         logger.debug("Run: %r --> %r -- of array: %r", run, run.created_at, run in runs)
#         assert run.created_at >= nrun.created_at, "Run should be created after %r" % nrun.created_at.isoformat()

#     logger.debug("Runs after: %r --- num: %r", runs_after, len(runs_after))


@requires_live_token
@pytest.mark.parametrize("git_ref", [(None, None)], indirect=True)
@pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
def test_get_runs_by_date(github_service: models.GithubTestingService, git_ref, test_instance):
    # retrieve repo and ref info
    ref_type, ref_value, ref = git_ref
    # get all available runs (no branch or tag or creation date is used)
    runs = github_service._gh_rest_service\
        .fetch_workflow_runs_by_test_instance(test_instance,
                                              branch=github.GithubObject.NotSet,
                                              tag=github.GithubObject.NotSet,
                                              created=github.GithubObject.NotSet)
    logger.debug("Runs: %r", runs)

    # get the latest n runs
    n = round(len(runs) / 2)
    nrun = runs[n]
    logger.debug("N=%d run: %r --> %r", n, nrun, nrun.created_at)
    for run in runs:
        logger.debug("Run: %r --> %r -- %r", run, run.created_at, run.created_at > nrun.created_at)
    logger.debug("Number of runs: %d", len(runs))

    # get all runs after nrun
    runs_after = [_ for _ in github_service._gh_rest_service.fetch_workflow_runs_by_test_instance(
        test_instance,
        branch=github.GithubObject.NotSet,
        tag=github.GithubObject.NotSet,
        created="{}..{}".format(nrun.created_at.isoformat(),
                                runs[0].created_at.isoformat()))]
    logger.debug("Runs after: %r --- num: %r", runs_after, len(runs_after))
    # check number of runs
    assert len(runs_after) == n + 1
    # check run creation time
    for run in runs_after:
        logger.debug("Run: %r --> %r -- of array: %r", run, run.created_at, run in runs)
        assert run.created_at >= nrun.created_at, "Run should be created after %r" % nrun.created_at.isoformat()

    logger.debug("Runs after: %r --- num: %r", runs_after, len(runs_after))


# @pytest.mark.skipif(not token, reason="Github token not set")
# @pytest.mark.parametrize("git_ref", [("branch", "main"), ("tag", "0.1.0"), ("tag", "0.3.0")], indirect=True)
# @pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
# def test_instance_builds_versioned_by_revision(
#         github_service: models.GithubTestingService, git_ref, test_instance):

#     ref_type, ref_value, ref = git_ref
#     repo = test_instance.test_suite.workflow_version.repository
#     assert repo
#     assert repo.revision.main_ref.shorthand == ref_value or "main"

#     _, repository, workflow_id = github_service._get_workflow_info(test_instance.resource)
#     repo = GithubWorkflowRepository(repository)
#     for w in repo.get_workflows():
#         logger.debug("Workflow: %r", w)

#     gh_workflow = github_service._get_gh_workflow(repository, workflow_id)
#     logger.debug("Gh Workflow: %r", gh_workflow)

#     branch_runs = list(run for run in itertools.islice(
#         github_service.__get_gh_workflow_runs__(gh_workflow, branch=ref_value), build_query_limit))
#     logger.debug("Runs: %r", branch_runs)

#     instance_runs = github_service.get_test_builds(test_instance, limit=len(branch_runs))
#     logger.debug("Instance runs: %r", instance_runs)

#     assert len(instance_runs) == len(branch_runs), "Unexpected number of runs for the instance revision"

#     branch_run_ids = [_.id for _ in branch_runs]
#     instance_run_ids = [_.build_number for _ in instance_runs]
#     found = []
#     not_found = []
#     for run in branch_run_ids:
#         if run in instance_run_ids:
#             found.append(run)
#         else:
#             not_found.append(run)
#     logger.debug("Found: %r", found)
#     logger.debug("Not found: %r", not_found)

@requires_live_token
# @pytest.mark.parametrize("git_ref", [("branch", "main"), ("tag", "0.1.0"), ("tag", "0.3.0")], indirect=True)
# @pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
def test_instance_builds_versioned_by_revision(github_service: models.GithubTestingService,
                                               versioned_github_workflow: Workflow,
                                               versioned_workflow_versions: list[str]):

    # Check that the workflow has the expected number of versions
    for version in versioned_workflow_versions:
        logger.info("Testing version: %s", version)
        test_instance = versioned_github_workflow.versions[version].test_suites[0].test_instances[0]
        branch, tag, created = get_workflow_params(test_instance)

        branch_runs = github_service._gh_rest_service\
            .fetch_workflow_runs_by_test_instance(test_instance, branch=branch, tag=tag, created=github.GithubObject.NotSet)
        logger.debug("Runs: %r", branch_runs)

        instance_runs = github_service.get_test_builds(test_instance, limit=len(branch_runs))
        logger.debug("Instance runs: %r", instance_runs)

        assert len(instance_runs) == len(branch_runs), "Unexpected number of runs for the instance revision"

        branch_run_ids = [_.id for _ in branch_runs]
        instance_run_ids = [_.build_number for _ in instance_runs]
        found = []
        not_found = []
        for run in branch_run_ids:
            if run in instance_run_ids:
                found.append(run)
            else:
                not_found.append(run)
        logger.debug("Found: %r", found)
        logger.debug("Not found: %r", not_found)


@requires_live_token
def test_instance_builds_versioned_by_date(mocker,
                                           github_service: models.GithubTestingService, test_instance_one_version):

    assert not test_instance_one_version.test_suite.workflow_version.previous_version
    assert not test_instance_one_version.test_suite.workflow_version.next_version

    logger.debug("Test instance: %r", test_instance_one_version)
    logger.debug("Workflow version: %s", test_instance_one_version.test_suite.workflow_version.version)
    logger.debug("Repo revision main ref: %s", test_instance_one_version.test_suite.workflow_version.repository)

    # Set the items limit
    items_limit = 100

    # First consider the "main" branch with all its builds
    repo = test_instance_one_version.test_suite.workflow_version.repository
    assert repo
    # Save the original revision in any and remove it from the repo
    original_revision = repo.revision
    logger.debug("Original revision: %r", original_revision)

    # Patch the repo method "get_revision" to return None
    mocker.patch.object(repo, "get_revision", return_value=None)

    # Get all workflow runs (latest)
    # NOTE: builds are ordered by creation date descending
    all_runs = github_service._gh_rest_service.fetch_workflow_runs_by_test_instance(
        test_instance_one_version, branch=github.GithubObject.NotSet,
        tag=github.GithubObject.NotSet, created=github.GithubObject.NotSet)

    # Uncomment just to check the runs
    # assert len(all_runs) == 6, "Unexpected number of runs"
    # for run in all_runs:
    #     logger.debug("Run: {} created at {} updated at {} attempts {}".format(run, run.created_at, run.updated_at, run.raw_data.get("run_attempt")))

    # Fetch instance builds
    instance_all_builds = github_service.get_test_builds(test_instance_one_version)
    for instance in instance_all_builds:
        logger.debug("Instance run: %r", instance)

    # By construction, the 'main' version contains all the workflow runs/builds
    assert len(instance_all_builds) == len(all_runs), "Unexpected number of runs for the instance revision"
    # Uncomment for debugging
    for run in all_runs:
        logger.debug("Build %r created at %r updated at %r", run, run.created_at, run.updated_at)

    # cross-check runs and builds
    branch_run_ids = [_.id for _ in all_runs]
    instance_run_ids = [_.build_number for _ in instance_all_builds]
    found = []
    not_found = []
    for run in branch_run_ids:
        if run in instance_run_ids:
            found.append(run)
        else:
            not_found.append(run)
    logger.debug("Found: %r", found)
    logger.debug("Not found: %r", not_found)

    ##########################################################################################################
    # CASE A: simulate latest version with at least one previous version
    ##########################################################################################################

    # FIXME: the previous version is using builds which comes after the target version of the test case
    for b in instance_all_builds:
        logger.debug("Instance: %r - %r", b, b.created_at)
    logger.debug("Build split: %r", datetime.fromtimestamp(all_runs[2].created_at.timestamp()))
    v1 = MagicMock()
    v1.created = datetime.fromtimestamp(all_runs[3].created_at.timestamp())
    test_instance_one_version.test_suite.workflow_version.previous_version = v1
    test_instance_one_version.uuid = uuid.uuid4()
    test_instance_one_version.test_suite.workflow_version.created = datetime.fromtimestamp(all_runs[2].created_at.timestamp())
    test_instance_one_version.test_suite.workflow_version.next_version = None

    assert test_instance_one_version.test_suite.workflow_version.previous_version

    workflow_params = get_workflow_params(test_instance_one_version)
    logger.debug("Workflow params: %r", workflow_params)

    instance_builds = github_service.get_test_builds(test_instance_one_version, limit=items_limit)
    logger.debug("Instance runs: %r --> count: %d", instance_builds, len(instance_builds))

    instance_run_ids = [_.build_number for _ in instance_builds]
    found = []
    not_found = []
    for run in all_runs:
        if run.id in instance_run_ids:
            found.append(run)
        else:
            not_found.append(run)
    logger.debug("Found: %r", [f"{x}: {x.created_at}" for x in found])
    logger.debug("Not found: %r", [f"{x}: {x.created_at}" for x in not_found])

    assert len(instance_builds) == len(all_runs[0:3]), "Unexpected number of runs for the instance revision"

    ##########################################################################################################
    # CASE B: simulate a version with at least one next version
    ##########################################################################################################
    # Remove the previous version
    test_instance_one_version.test_suite.workflow_version.previous_version = None
    # Change the UUID to simulate a new version
    test_instance_one_version.uuid = uuid.uuid4()
    # Prepare the next version
    target_version = test_instance_one_version.test_suite.workflow_version
    v2 = MagicMock()
    target_version.next_version = v2
    target_version.created = datetime.fromtimestamp(all_runs[5].created_at.timestamp())
    v2.created = datetime.fromtimestamp(all_runs[4].created_at.timestamp())

    instance_builds = github_service.get_test_builds(test_instance_one_version, limit=items_limit)
    logger.debug("Instance runs: %r", instance_builds)

    assert len(instance_builds) == len([_ for _ in all_runs if _.created_at < target_version.created]), \
        "Unexpected number of runs for the instance revision"

    ##########################################################################################################
    # CASE C: simulate a version with at least one previous and next version
    ##########################################################################################################
    # Remove the previous version
    test_instance_one_version.test_suite.workflow_version.previous_version = None
    # Change the UUID to simulate a new version
    test_instance_one_version.uuid = uuid.uuid4()
    # Set the reference to the target version
    target_version = test_instance_one_version.test_suite.workflow_version
    # Prepare the previous version
    v1 = MagicMock()
    target_version.previous_version = v1
    v1.created = datetime.fromtimestamp(all_runs[8].created_at.timestamp())

    instance_builds = github_service.get_test_builds(test_instance_one_version, limit=items_limit)
    logger.debug("Instance runs: %r", instance_builds)
    assert len(instance_builds) == \
        len([run for run in all_runs[5:7]]), \
        "Unexpected number of runs for the instance revision"


@requires_live_token
@pytest.mark.skip(reason="skip this test by default")
@pytest.mark.parametrize("git_ref", [("tag", "0.3.0")], indirect=True)
@pytest.mark.parametrize("test_instance", [workflow_tests_resource], indirect=True)
def test_versioned_instance_new_build(
        github_service: models.GithubTestingService, git_ref, test_instance):

    assert test_instance.resource == workflow_tests_resource

    ref_type, ref_value, ref = git_ref
    repo = test_instance.test_suite.workflow_version.repository
    assert repo
    assert repo.revision.main_ref.shorthand == ref_value

    last_build = github_service.get_last_test_build(test_instance)
    assert last_build, "Last build not found"

    assert github_service.start_test_build(test_instance), "Test instance build not started"


@requires_live_token
def test_instance_list_gh_workflows(github_service: models.GithubTestingService, repo_full_name):
    repo = github_service._gh_rest_service._gh_service.get_repo(repo_full_name)
    for w in repo.get_workflows():
        logger.debug("Workflow: %r", w)


@requires_live_token
@pytest.mark.parametrize("git_ref", [
    ("branch", "main"),
    ("tag", "0.1.0"),
    ("tag", "0.2.0"),
    ("tag", "0.3.0")], indirect=True)
def test_batch_update_single_workflow(
        github_service: models.GithubTestingService,
        git_ref,
        test_instance):

    logger.debug(test_instance.external_link)

    # Create a list with both the original and cloned test instances
    test_instances = [test_instance]
    logger.debug("Test instances: %r", test_instances)

    test_instances = github_service.batch_update_workflows(test_instances)

    # check length of workflows
    assert len(test_instances) == 1, "Unexpected number of test instances returned"

    # Check the updated test instance
    updated_instance = test_instances.pop()
    assert updated_instance.external_link == test_instance.external_link, "Unexpected external link"
    assert updated_instance.test_suite.workflow_version == test_instance.test_suite.workflow_version, "Unexpected workflow version"
