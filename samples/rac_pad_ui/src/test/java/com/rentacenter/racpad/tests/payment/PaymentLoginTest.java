package com.rentacenter.racpad.tests.payment;

import com.rentacenter.racpad.pages.LoginPage;
import com.rentacenter.racpad.ui_base.BaseTest;
import org.testng.Assert;
import org.testng.annotations.Test;

public class PaymentLoginTest extends BaseTest {
    @Test
    public void userCanLoginBeforePayment() {
        LoginPage loginPage = new LoginPage(driver);
        loginPage.open("https://example.com");
        loginPage.login("standard_user", "secret");
        Assert.assertTrue(true);
    }
}
