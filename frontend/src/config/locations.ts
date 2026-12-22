/**
 * Curated geographic suggestions for address/location autocomplete fields.
 * Intentionally static and tenant-agnostic so no cross-company data is ever exposed.
 */

export const COUNTRIES: string[] = [
  "India",
  "United States",
  "United Kingdom",
  "Canada",
  "Australia",
  "United Arab Emirates",
  "Singapore",
  "Germany",
  "France",
  "Japan",
  "Netherlands",
  "Malaysia",
  "Saudi Arabia",
  "South Africa",
  "New Zealand",
];

const STATES_BY_COUNTRY: Record<string, string[]> = {
  india: [
    "Andhra Pradesh",
    "Bihar",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Karnataka",
    "Kerala",
    "Madhya Pradesh",
    "Maharashtra",
    "Odisha",
    "Punjab",
    "Rajasthan",
    "Tamil Nadu",
    "Telangana",
    "Uttar Pradesh",
    "West Bengal",
  ],
  "united states": [
    "California",
    "Colorado",
    "Florida",
    "Georgia",
    "Illinois",
    "Massachusetts",
    "Michigan",
    "New Jersey",
    "New York",
    "North Carolina",
    "Ohio",
    "Oregon",
    "Pennsylvania",
    "Texas",
    "Virginia",
    "Washington",
  ],
  "united kingdom": ["England", "Northern Ireland", "Scotland", "Wales"],
  canada: [
    "Alberta",
    "British Columbia",
    "Manitoba",
    "Nova Scotia",
    "Ontario",
    "Quebec",
    "Saskatchewan",
  ],
  australia: [
    "Australian Capital Territory",
    "New South Wales",
    "Queensland",
    "South Australia",
    "Tasmania",
    "Victoria",
    "Western Australia",
  ],
  "united arab emirates": [
    "Abu Dhabi",
    "Ajman",
    "Dubai",
    "Fujairah",
    "Ras Al Khaimah",
    "Sharjah",
    "Umm Al Quwain",
  ],
  singapore: ["Central Region", "East Region", "North Region", "North-East Region", "West Region"],
  germany: [
    "Baden-Württemberg",
    "Bavaria",
    "Berlin",
    "Hamburg",
    "Hesse",
    "Lower Saxony",
    "North Rhine-Westphalia",
  ],
};

const CITIES_BY_COUNTRY: Record<string, string[]> = {
  india: [
    "Ahmedabad",
    "Bengaluru",
    "Chennai",
    "Coimbatore",
    "Delhi",
    "Hyderabad",
    "Jaipur",
    "Kochi",
    "Kolkata",
    "Mumbai",
    "Noida",
    "Pune",
    "Surat",
    "Thiruvananthapuram",
  ],
  "united states": [
    "Atlanta",
    "Austin",
    "Boston",
    "Chicago",
    "Dallas",
    "Denver",
    "Houston",
    "Los Angeles",
    "Miami",
    "New York",
    "Portland",
    "San Francisco",
    "Seattle",
  ],
  "united kingdom": ["Birmingham", "Bristol", "Edinburgh", "Glasgow", "Leeds", "London", "Manchester"],
  canada: ["Calgary", "Edmonton", "Montreal", "Ottawa", "Toronto", "Vancouver"],
  australia: ["Adelaide", "Brisbane", "Canberra", "Melbourne", "Perth", "Sydney"],
  "united arab emirates": ["Abu Dhabi", "Ajman", "Dubai", "Sharjah"],
  singapore: ["Singapore"],
  germany: ["Berlin", "Cologne", "Frankfurt", "Hamburg", "Munich", "Stuttgart"],
};

export function getStatesForCountry(country: string): string[] {
  const key = country.trim().toLowerCase();
  if (!key) return [];
  return STATES_BY_COUNTRY[key] ?? [];
}

export function getCitiesForCountry(country: string): string[] {
  const key = country.trim().toLowerCase();
  if (!key) {
    // Offer a concise list of major logistics hubs when no country is selected yet.
    return ["Bengaluru", "Chennai", "Delhi", "Dubai", "Kochi", "London", "Mumbai", "New York", "Seattle", "Singapore"];
  }
  return CITIES_BY_COUNTRY[key] ?? [];
}
