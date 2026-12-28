# Weekly meal planning and shared grocery lists

HomeboardTouch includes a private weekly meal calendar and live grocery list.
No new integrations, AI model, or paid service is required. Household sign-in is
required for both features. All signed-in devices see the same server-side data.

## Plan meals

Choose **Meals** in the touchscreen or phone navigation. Browse weeks using the
arrow buttons or return to the current week. Each day has Breakfast, Lunch,
Dinner and Snack slots. Add more than one item if needed (up to 12 meals per day).

- Choose a saved recipe, or type a custom meal such as leftovers/eating out.
- Change servings and add notes, then save. Original recipe servings are used
  by default. If a recipe does not specify servings, quantities stay unscaled
  and the grocery list flags them for review.
- You can also open a saved recipe and select **Plan meal**.
- Tap the meal to edit, remove or open **Cook recipe**. The cooking view shows
  the planned serving quantities, checkable directions and original sources.
  Directions are not automatically modified.

A meal stores a snapshot of its recipe so an older meal doesn't disappear or
change unexpectedly when a recipe is edited/deleted. Editing a meal reloads the
current recipe when available; if the recipe was deleted, the saved copy is kept.

## Calendar

Planned meals appear as colored all-day entries with a meal emoji and type,
e.g. "Dinner: Pasta", inside the existing HomeboardTouch Calendar and Agenda.
Tap the entry to open meal details, edit/remove it, or start cooking. A change
on a signed-in device refreshes its calendar immediately; other active signed-in
calendar screens check about every 30 seconds.

This is a **local HomeboardTouch calendar overlay**. It does not create, modify
or delete Google Calendar or iCal events, so no new Google permissions or external
calendar writes are required.

## Shared grocery list

Choose **Groceries** or the Grocery list button on the meal plan. Both views
share the selected week. The list is generated from all saved recipe meals in
that week, with serving adjustments. Add arbitrary items such as paper towels
manually. Tap the checkbox when an item is purchased, or **Have it** to exclude it
from shopping because you already have it. Both are reversible. Remove manual
items with Remove; generated items update when meals are changed/removed.

- Quantities combine only for matching ingredient names and compatible units.
- US cups, tablespoons and teaspoons combine within US volume. Metric mass
  (g/kg), metric volume (mL/L), US mass (oz/lb) and recognized count units combine
  within their own groups. No conversion between weight and volume occurs.
- Exact fractions, common Unicode fractions and mixed quantities are recognized.
  Unclear ranges, ambiguous package sizes, quantities like "salt to taste", and
  incompatible descriptions stay separate. The original ingredient text is
  preserved when the parser cannot confidently scale it; review flags identify
  these lines. Ingredient synonyms/plurals and prep variants are not guessed.
- Purchased/pantry states are shared and persist per week. If a generated amount
  changes, the new quantity must be checked again. Manual items remain until
  removed; pantry checks are not a persistent inventory across weeks.
- Other open meal/grocery screens check for server changes approximately every
  10 seconds while visible. There is no offline write queue; an active network
  connection to your HomeboardTouch server is required.

All new records are stored inside the existing private `recipes.sqlite3` database.
The tables initialize automatically; no manual schema migration or new container
is required. Back up appdata (including this database and recipe photos) before
updating the development build. If the preferred calendar week start is changed,
weekly list statuses and manual items still belong to their original week-start
date, so switch to that date grouping again to access them.
