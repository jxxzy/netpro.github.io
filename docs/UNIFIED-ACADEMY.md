# Unified Learning Academy — migration contract
Phase 1: identical shared navigation and design foundation; course-specific runtimes, URLs, storage, PDFs and tests retained.
Target layout: src/components, src/styles, src/animations, src/features, src/runtimes, content, practicals, materials, public, scripts, tests, docs. Existing paths are deliberately retained until migration and regression testing are complete.
Acceptance: 100 independently tested common features and 60 distinct used animations; shared dashboard/sidebar, responsive and offline behavior; visual comparisons on mobile/tablet/desktop; original course functionality preserved; all CI and live checks pass before merge. Physical hardware and PDF permissions remain separate gates. Do not claim final stable from this phase.
