/**
 * Smart Hardware — Footer
 * Renders the shared footer across all storefront pages.
 */

export function renderFooter() {
    const footer = document.getElementById('site-footer');
    if (!footer) return;

    footer.innerHTML = `
        <footer class="store-footer">
            <div class="footer-container">
                <div class="footer-grid">
                    <div class="footer-col">
                        <h4>Smart Hardware</h4>
                        <p>Your trusted partner for quality hardware products. Electrical, plumbing, tools, and more.</p>
                    </div>
                    <div class="footer-col">
                        <h4>Quick Links</h4>
                        <ul>
                            <li><a href="products.html">Shop</a></li>
                            <li><a href="login.html">Login</a></li>
                            <li><a href="login.html">Register</a></li>
                        </ul>
                    </div>
                    <div class="footer-col">
                        <h4>Categories</h4>
                        <ul>
                            <li><a href="products.html?category=1">Electrical</a></li>
                            <li><a href="products.html?category=5">Plumbing</a></li>
                            <li><a href="products.html?category=8">Tools</a></li>
                            <li><a href="products.html?category=11">Pumps</a></li>
                        </ul>
                    </div>
                    <div class="footer-col">
                        <h4>Contact</h4>
                        <ul>
                            <li>Kathmandu, Nepal</li>
                            <li>+977 9841234567</li>
                            <li>info@smarthardware.com.np</li>
                        </ul>
                    </div>
                </div>
                <div class="footer-bottom">
                    <p>&copy; 2026 Smart Hardware. All rights reserved.</p>
                </div>
            </div>
        </footer>
    `;
}
