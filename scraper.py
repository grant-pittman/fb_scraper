# scraper.py
import asyncio
import csv
import os
from datetime import datetime
from playwright.async_api import async_playwright
import config

async def main():
    """
    Main function to run the scraping process.
    Connects to an existing Chrome instance and scrapes Facebook Marketplace.
    """
    async with async_playwright() as p:
        print("Connecting to your existing Chrome browser...")
        try:
            # This is the key part: connecting to the browser you launched with a debugging port
            browser = await p.chromium.connect_over_cdp("http://localhost:9222")
            context = browser.contexts[0] # Use the default browser context
            page = context.pages[0] # Use the existing open tab
            print("Successfully connected!")
        except Exception as e:
            print("\n--- CONNECTION FAILED ---")
            print("Could not connect to the browser. Please follow these steps:")
            print("1. Close ALL instances of Google Chrome.")
            print("2. Launch Chrome from your command line with a debugging flag.")
            print("   - On macOS: /Applications/Google\\ Chrome.app/Contents/MacOS/Google\\ Chrome --remote-debugging-port=9222")
            print("   - On Windows: C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe --remote-debugging-port=9222")
            print("3. Make sure you are logged into Facebook in that browser instance.")
            print("4. Rerun this script.")
            print(f"\nError details: {e}")
            return

        # Now that we're connected, let's start the automation
        print(f"Navigating to Facebook Marketplace: {config.MARKETPLACE_URL}")
        await page.goto(config.MARKETPLACE_URL, wait_until="load", timeout=60000)

        # Wait for the search input to be visible and then perform a search
        print(f"Searching for: '{config.SEARCH_TERM}'")
        
        # Try to find the search input - Facebook has multiple search inputs, so we need to be more specific
        # First, let's wait for the page to fully load (use shorter timeout for networkidle)
        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except:
            # If networkidle times out, just wait for DOM content loaded
            await page.wait_for_load_state("domcontentloaded")
        
        # Try to find the main search input in the marketplace area
        # Facebook often has multiple search inputs, so we'll try different approaches
        search_input = None
        
        # Try different selectors in order of preference
        search_selectors = [
            'input[aria-label="Search Marketplace"]',
            'input[placeholder="Search Marketplace"]',
            'input[type="search"]'
        ]
        
        for selector in search_selectors:
            try:
                search_inputs = await page.locator(selector).all()
                if search_inputs:
                    # Use the first visible search input
                    for input_elem in search_inputs:
                        if await input_elem.is_visible():
                            search_input = input_elem
                            print(f"Found search input using selector: {selector}")
                            break
                    if search_input:
                        break
            except:
                continue
        
        if not search_input:
            print("Could not find search input. The page structure may have changed.")
            print("Taking a screenshot for debugging...")
            await page.screenshot(path="debug_no_search_input.png")
            return
        
        # Click and fill the search box
        await search_input.click()
        await search_input.fill(config.SEARCH_TERM)
        
        # Press Enter to submit the search
        await page.keyboard.press("Enter")
        print("Search submitted. Waiting for results to load...")
        
        # Wait for the search results grid to appear
        print("Waiting for search results to load...")
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except:
            # If networkidle times out, just wait for DOM content loaded and add a small delay
            await page.wait_for_load_state("domcontentloaded")
            await page.wait_for_timeout(3000)  # Wait 3 seconds for dynamic content
        
        # Try multiple selectors for the results container as Facebook changes their structure frequently
        results_selectors = [
            'div[aria-label="Collection of Marketplace items"]',
            '[data-testid="marketplace_search_results"]',
            'div[role="main"] div[style*="display: grid"]',
            'div[data-pagelet="MarketplaceSearchResults"]'
        ]
        
        results_selector = None
        for selector in results_selectors:
            try:
                await page.wait_for_selector(selector, timeout=10000)
                results_selector = selector
                print(f"Found results using selector: {selector}")
                break
            except:
                continue
        
        if not results_selector:
            print("Could not find search results container. The page structure may have changed.")
            print("Taking a screenshot for debugging...")
            await page.screenshot(path="debug_no_results.png")
            return

        print("\n--- SCRAPING INITIAL RESULTS ---")
        
        # Try multiple selectors for individual listings
        listing_selectors = [
            f'{results_selector} a[href*="/marketplace/item/"]',
            f'{results_selector} div[role="article"]',
            f'{results_selector} div[data-testid*="marketplace"]',
            f'{results_selector} > div > div > div',  # More specific nesting
            f'{results_selector} > div > div'  # Fallback to original
        ]
        
        listings = []
        for selector in listing_selectors:
            try:
                listings = await page.locator(selector).all()
                if listings:
                    print(f"Found {len(listings)} listings using selector: {selector}")
                    # Debug: show first few elements
                    for i, listing in enumerate(listings[:3]):
                        try:
                            text_preview = await listing.inner_text()
                            print(f"  Preview {i+1}: {text_preview[:100]}...")
                        except:
                            print(f"  Preview {i+1}: Could not get text")
                    break
            except Exception as e:
                print(f"Selector {selector} failed: {e}")
                continue

        if not listings:
            print("No listings found. The page structure may have changed.")
            print("Taking a screenshot for debugging...")
            await page.screenshot(path="debug_no_listings.png")
            return
            
        # Prepare CSV file
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_filename = f"marketplace_listings_{timestamp}.csv"
        csv_path = os.path.join(os.getcwd(), csv_filename)
        
        # List to store all scraped data
        scraped_data = []
        
        count = 0
        for i, listing in enumerate(listings):
            if count >= config.MAX_LISTINGS_TO_SCRAPE:
                break
            try:
                # Scrape the data from each listing
                listing_text = await listing.inner_text()
                if not listing_text.strip():
                    print(f"Listing {i+1}: Empty content, skipping...")
                    continue

                # Try to extract structured data
                lines = [line.strip() for line in listing_text.split('\n') if line.strip()]
                
                # Look for price patterns
                price = "N/A"
                title = "N/A"
                location = "N/A"
                
                for line in lines:
                    # Look for price (usually starts with $ or contains common price indicators)
                    if any(indicator in line for indicator in ['$', 'Free', 'Negotiable', 'Contact']) and not price:
                        price = line
                    # Look for title (usually longer text, not just numbers or single words)
                    elif len(line) > 5 and not any(char.isdigit() for char in line[:3]) and title == "N/A":
                        title = line
                    # Look for location (often contains city names or "in [location]")
                    elif ' in ' in line.lower() and location == "N/A":
                        location = line

                # If we still don't have a title, use the first substantial line
                if title == "N/A" and lines:
                    title = lines[0]

                # Try to get the listing URL
                listing_url = "N/A"
                try:
                    href = await listing.get_attribute('href')
                    if href:
                        if href.startswith('/'):
                            listing_url = f"https://www.facebook.com{href}"
                        else:
                            listing_url = href
                except:
                    pass
                
                # Store data for CSV export
                listing_data = {
                    'listing_number': count + 1,
                    'title': title,
                    'price': price,
                    'location': location,
                    'url': listing_url,
                    'raw_text': listing_text,
                    'search_term': config.SEARCH_TERM,
                    'scraped_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                }
                scraped_data.append(listing_data)
                
                print(f"Listing {count + 1}:")
                print(f"  Title: {title}")
                print(f"  Price: {price}")
                print(f"  Location: {location}")
                print(f"  URL: {listing_url}")
                print(f"  Raw text: {listing_text[:100]}..." if len(listing_text) > 100 else f"  Raw text: {listing_text}")
                print("-" * 40)
                count += 1
                
            except Exception as e:
                # This might happen if an element isn't a real listing (e.g., an ad or spacer)
                print(f"Listing {i+1}: Could not process element, skipping. Error: {e}")
                continue

        print(f"\nScraping complete. Found {count} listings.")
        
        # Save data to CSV
        if scraped_data:
            try:
                with open(csv_path, 'w', newline='', encoding='utf-8') as csvfile:
                    fieldnames = ['listing_number', 'title', 'price', 'location', 'url', 'raw_text', 'search_term', 'scraped_at']
                    writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
                    
                    writer.writeheader()
                    for listing in scraped_data:
                        writer.writerow(listing)
                
                print(f"\n✅ Data saved to CSV file: {csv_path}")
                print(f"   File contains {len(scraped_data)} listings")
            except Exception as e:
                print(f"\n❌ Error saving CSV file: {e}")
        else:
            print("\n⚠️  No data to save to CSV")
        
        # We are not closing the browser since we connected to it,
        # we are just letting the script finish.
        print("Script finished. You can now close your Chrome browser normally.")

if __name__ == "__main__":
    asyncio.run(main())