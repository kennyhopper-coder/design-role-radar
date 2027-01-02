const byId = id => document.getElementById(id);
const filters = byId('filters');
const jobList = byId('jobs');
const count = byId('count');
const storageKey = 'design-role-radar-saved';
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem(storageKey) || '[]')); } catch {}
let jobs = [];
const dateFormat = new Intl.DateTimeFormat('en-US', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Los_Angeles'
});

function message(text) {
  const node = document.createElement('p');
  node.className = 'empty';
  node.textContent = text;
  jobList.replaceChildren(node);
}

function recencyDate(job) {
  return (job.posted || job.firstSeen || '').slice(0, 10);
}
function newestFirst(a, b) {
  return recencyDate(b).localeCompare(recencyDate(a)) ||
    a.company.localeCompare(b.company) || a.title.localeCompare(b.title) || a.id.localeCompare(b.id);
}

function renderJobs() {
  const query = byId('query').value.toLowerCase().trim();
  const mode = byId('mode').value;
  const topic = byId('topic').value;
  const view = byId('view').value;
  const matches = jobs.filter(job =>
    (!query || [job.title, job.company, job.location, ...job.topics].join(' ').toLowerCase().includes(query)) &&
    (!mode || job.mode === mode) && (!topic || job.topics.includes(topic)) &&
    (view !== 'priority' || job.priorityRank != null) &&
    (view !== 'watch' || job.watch) && (view !== 'saved' || saved.has(job.id))
  );
  count.textContent = `${matches.length} ${matches.length === 1 ? 'match' : 'matches'}`;
  if (!matches.length) {
    message(jobs.length ? 'No roles match these filters.' : 'No eligible openings in the latest scan. Check source coverage below.');
    return;
  }
  jobList.replaceChildren(...matches.map(renderJob));
}

function renderJob(job) {
  const role = byId('role').content.firstElementChild.cloneNode(true);
  const link = role.querySelector('.role-link');
  link.href = job.url;
  link.textContent = job.title;
  role.querySelector('.company').textContent = job.company;
  role.querySelector('.location').textContent = job.location;
  const day = recencyDate(job);
  const when = day ? ` · ${job.posted ? 'Posted' : 'First tracked'} ${day}` : '';
  role.querySelector('.attribution').textContent = job.source + when + (job.stale ? ' · recheck listing' : '');
  for (const topic of job.topics) {
    const item = document.createElement('li');
    item.textContent = topic;
    role.querySelector('.topics').append(item);
  }
  const button = role.querySelector('.save');
  const setSavedState = () => {
    button.textContent = saved.has(job.id) ? 'Saved' : 'Save';
    button.setAttribute('aria-pressed', String(saved.has(job.id)));
    button.setAttribute('aria-label', `${button.textContent} ${job.title} at ${job.company}`);
  };
  setSavedState();
  button.addEventListener('click', () => {
    if (saved.has(job.id)) saved.delete(job.id);
    else saved.add(job.id);
    try { localStorage.setItem(storageKey, JSON.stringify([...saved])); } catch {}
    if (byId('view').value === 'saved') renderJobs();
    else setSavedState();
  });
  return role;
}

function renderSources(sources, statuses) {
  const container = byId('source-list');
  for (const source of sources) {
    const item = document.createElement('div');
    item.className = 'source';
    const link = document.createElement('a');
    link.href = source.url;
    link.textContent = source.name;
    item.append(link);
    if (source.portland) {
      const local = document.createElement('a');
      local.href = source.portland;
      local.textContent = 'Portland';
      local.setAttribute('aria-label', `${source.name} Portland search`);
      item.append(local);
    }
    const state = statuses[source.id];
    const note = document.createElement('small');
    if (state?.state === 'unavailable') note.textContent = 'Feed unavailable at last scan';
    else if (state) note.textContent = `${state.state === 'web checked' ? 'Public web search' : 'Automatic feed'} · ${state.count} eligible`;
    else note.textContent = source.kind === 'web' ? 'Open source to search' : 'Waiting for first scan';
    if (source.priorityRank != null) note.textContent = `Priority ${source.priorityRank} · ${note.textContent}`;
    item.append(note);
    container.append(item);
  }
}

async function getJson(path) {
  const response = await fetch(path, {cache: 'no-cache'});
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

filters.addEventListener('input', renderJobs);
filters.addEventListener('submit', event => event.preventDefault());
const [catalog, snapshot] = await Promise.allSettled([getJson('sources.json'), getJson('jobs.json')]);
jobList.setAttribute('aria-busy', 'false');
if (catalog.status === 'fulfilled') renderSources(catalog.value, snapshot.value?.sources || {});
if (snapshot.status === 'fulfilled') {
  jobs = snapshot.value.jobs.slice().sort(newestFirst);
  byId('scan-date').textContent = dateFormat.format(new Date(snapshot.value.updated)) + ' PT';
  const states = Object.values(snapshot.value.sources);
  const good = states.filter(status => status.state !== 'unavailable').length;
  byId('scan-coverage').textContent = `${good} sources checked`;
  renderJobs();
} else {
  byId('scan-date').textContent = 'Unavailable';
  message('The job feed could not load. Open a career page below or reload to try again.');
}
