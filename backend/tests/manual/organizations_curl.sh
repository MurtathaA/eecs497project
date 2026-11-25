#!/bin/bash
# Manual API checks for organization routes. Run with the server on port 8000.

URL="http://localhost:8000/api/organizations/"
JSON="Content-Type: application/json"

run() {
  echo "== $1 (expect $2)"
  shift 2
  curl -s -w "\n-> %{http_code}\n\n" "$@"
}


# POST org tests
run "Valid org" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Ann Arbor Food Bank", "description": "Weekly pantry", "time_zone": "America/Detroit"}'
run "No description" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "No Description Org", "time_zone": "America/Chicago"}'
run "Trimmed name" 201 -X POST "$URL" -H "$JSON" \
  -d '{"name": "  Trimmed Org  ", "time_zone": "America/Detroit"}'
run "Blank name" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "   ", "time_zone": "America/Detroit"}'
run "Missing name" 400 -X POST "$URL" -H "$JSON" \
  -d '{"time_zone": "America/Detroit"}'
run "Name is a number" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": 123, "time_zone": "America/Detroit"}'
run "Name too long" 400 -X POST "$URL" -H "$JSON" \
  -d "{\"name\": \"$(printf 'a%.0s' {1..151})\", \"time_zone\": \"America/Detroit\"}"
run "Description is a number" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test", "description": 5, "time_zone": "America/Detroit"}'
run "Missing time zone" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test"}'
run "Invalid time zone" 400 -X POST "$URL" -H "$JSON" \
  -d '{"name": "Test", "time_zone": "Mars/Base"}'
run "No body" 400 -X POST "$URL"
run "Body is a list" 400 -X POST "$URL" -H "$JSON" -d '[1, 2, 3]'
run "Typo URL" 404 "http://localhost:8000/api/organisations/"
run "Wrong method" 405 -X DELETE "$URL"

# GET all orgs
run "List organizations" 200 "$URL"

# GET an org test
# assumptions: org w/ id 1 exists, org w/ id 9999 doesn't exists
run "Get existing org" 200 "${URL}1"
run "Get non-existing org" 404 "${URL}9999"
run "Get non-number ID" 404 "${URL}abc"
run "Update non-existing org" 404 "${URL}9999"

# PATCH test, assumptions: org w/ id 1 exists, org w/ id 9999 doesn't exists
# assumptions: org w/ id 1 exists, org w/ id 9999 doesn't exists
run "Update name" 200 -X PATCH "${URL}1" -H "$JSON" \
  -d '{"name": "Renamed Food Bank"}'
run "Update time zone only" 200 -X PATCH "${URL}1" -H "$JSON" \
  -d '{"time_zone": "America/Chicago"}'
run "Clear description" 200 -X PATCH "${URL}1" -H "$JSON" \
  -d '{"description": null}'
run "Empty body object" 400 -X PATCH "${URL}1" -H "$JSON" -d '{}'
run "Only unknown fields" 400 -X PATCH "${URL}1" -H "$JSON" \
  -d '{"book": "Dune"}'
run "Blank name" 400 -X PATCH "${URL}1" -H "$JSON" -d '{"name": "   "}'
run "Invalid time zone" 400 -X PATCH "${URL}1" -H "$JSON" \
  -d '{"time_zone": "Mars/Base"}'
run "No body" 400 -X PATCH "${URL}1"
run "Missing org" 404 -X PATCH "${URL}9999" -H "$JSON" \
  -d '{"name": "Ghost"}'