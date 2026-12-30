The OpenAI-compatible provider names and API roots in shared/providers.json
were adapted from server/src/providers/index.ts in
https://github.com/tashfeenahmed/freellmapi/tree/f10250635aadf2eb5dfacb92ad553ff3f706b49b
(MIT, see LICENSE). Local Ollama, Gemini, DeepSeek, Anthropic, OpenAI and
custom endpoints were added separately. The transport and scheduling code
are implemented locally. No remote catalog, account, service or npm package
from FreeLLMAPI is required.
